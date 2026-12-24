// Where this Mac is, from macOS Location Services (Wi-Fi positioning).
//
//   locate(promptSeconds) -> Promise<{ ok: true, lat, lng, accuracy }
//                                  | { ok: false, code, message }>
//
// code is DENIED (the user or a system setting says no), TIMEOUT or ERROR.
// promptSeconds is how long to wait for an answer to the permission prompt.
//
// electron/main.js loads this into the Electron main process. It has to run
// there: macOS grants location to an app bundle, and CLLocationManager reports
// back through the main thread's run loop. build-mac.sh compiles it.

#import <CoreLocation/CoreLocation.h>
#import <Foundation/Foundation.h>
#define NAPI_VERSION 8
#include <node_api.h>

// How long to wait for a position once permission is there.
static const NSTimeInterval kFixSeconds = 18;
// The first position reported can be a remembered one. Older than this it is
// only used when no fresh one arrives.
static const NSTimeInterval kFreshSeconds = 60;

typedef void (^LWDone)(NSDictionary *result);

// Everything in this class runs on the main thread.
@interface LWLocator : NSObject <CLLocationManagerDelegate>
- (void)locateWithPromptSeconds:(NSTimeInterval)promptSeconds done:(LWDone)done;
@end

@implementation LWLocator {
  CLLocationManager *_manager;
  NSMutableArray<LWDone> *_waiting;
  CLLocation *_remembered;
  NSInteger _deadline;
}

- (instancetype)init {
  if ((self = [super init])) {
    _waiting = [NSMutableArray array];
    _manager = [[CLLocationManager alloc] init];
    _manager.desiredAccuracy = kCLLocationAccuracyBest;
    _manager.delegate = self;
  }
  return self;
}

- (void)locateWithPromptSeconds:(NSTimeInterval)promptSeconds done:(LWDone)done {
  [_waiting addObject:[done copy]];
  if (_waiting.count > 1) return;  // Shares the answer of the lookup under way.
  _remembered = nil;
  if (![CLLocationManager locationServicesEnabled]) {
    [self failWithCode:@"DENIED" message:@"Location Services are turned off"];
    return;
  }
  if (_manager.authorizationStatus == kCLAuthorizationStatusNotDetermined) {
    [self giveUpAfter:promptSeconds];
    [_manager requestWhenInUseAuthorization];
    // Asking for updates brings the prompt up too, on every macOS version.
    [_manager startUpdatingLocation];
    return;
  }
  [self proceed];
}

- (void)proceed {
  switch (_manager.authorizationStatus) {
    case kCLAuthorizationStatusNotDetermined:
      return;  // The prompt is still open.
    case kCLAuthorizationStatusDenied:
    case kCLAuthorizationStatusRestricted:
      [self failWithCode:@"DENIED" message:@"Location access is not allowed for LocWarp"];
      return;
    default:
      [self giveUpAfter:kFixSeconds];
      // Updates requested before permission was given may never start.
      [_manager stopUpdatingLocation];
      [_manager startUpdatingLocation];
  }
}

- (void)giveUpAfter:(NSTimeInterval)seconds {
  NSInteger mine = ++_deadline;
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(seconds * NSEC_PER_SEC)),
                 dispatch_get_main_queue(), ^{
    if (mine != self->_deadline || self->_waiting.count == 0) return;
    if (self->_remembered) {
      [self succeedWith:self->_remembered];
    } else {
      [self failWithCode:@"TIMEOUT" message:@"No position in time"];
    }
  });
}

- (void)succeedWith:(CLLocation *)location {
  [self finish:@{
    @"lat": @(location.coordinate.latitude),
    @"lng": @(location.coordinate.longitude),
    @"accuracy": @(location.horizontalAccuracy),
  }];
}

- (void)failWithCode:(NSString *)code message:(NSString *)message {
  [self finish:@{ @"code": code, @"message": message ?: @"" }];
}

- (void)finish:(NSDictionary *)result {
  [_manager stopUpdatingLocation];
  _deadline++;
  NSArray<LWDone> *waiting = [_waiting copy];
  [_waiting removeAllObjects];
  for (LWDone done in waiting) done(result);
}

#pragma mark - CLLocationManagerDelegate

- (void)locationManagerDidChangeAuthorization:(CLLocationManager *)manager {
  (void)manager;
  if (_waiting.count) [self proceed];
}

- (void)locationManager:(CLLocationManager *)manager
     didUpdateLocations:(NSArray<CLLocation *> *)locations {
  (void)manager;
  CLLocation *location = locations.lastObject;
  if (_waiting.count == 0 || location == nil || location.horizontalAccuracy < 0) return;
  if (-location.timestamp.timeIntervalSinceNow > kFreshSeconds) {
    _remembered = location;
    return;
  }
  [self succeedWith:location];
}

- (void)locationManager:(CLLocationManager *)manager didFailWithError:(NSError *)error {
  if (_waiting.count == 0) return;
  if (error.code == kCLErrorDenied) {
    // Also reported while the prompt is still open.
    if (manager.authorizationStatus != kCLAuthorizationStatusNotDetermined) {
      [self failWithCode:@"DENIED" message:error.localizedDescription];
    }
    return;
  }
  // "Unknown right now": CoreLocation keeps trying, so let it until the deadline.
  if (error.code == kCLErrorLocationUnknown) return;
  [self failWithCode:@"ERROR" message:error.localizedDescription];
}

@end

// Runs on the JavaScript side: settles the promise with an LWLocator result.
static void Settle(napi_env env, napi_value unused, void *context, void *data) {
  (void)unused;
  NSDictionary *result = (__bridge_transfer NSDictionary *)data;
  if (env == NULL) return;  // Node is shutting down.
  napi_value object, value;
  napi_create_object(env, &object);
  napi_get_boolean(env, result[@"code"] == nil, &value);
  napi_set_named_property(env, object, "ok", value);
  for (NSString *key in result) {
    id item = result[key];
    if ([item isKindOfClass:[NSNumber class]]) {
      napi_create_double(env, [item doubleValue], &value);
    } else {
      napi_create_string_utf8(env, [item UTF8String], NAPI_AUTO_LENGTH, &value);
    }
    napi_set_named_property(env, object, key.UTF8String, value);
  }
  napi_resolve_deferred(env, (napi_deferred)context, object);
}

static napi_value Locate(napi_env env, napi_callback_info info) {
  size_t argc = 1;
  napi_value arg = NULL;
  double promptSeconds = kFixSeconds;
  napi_get_cb_info(env, info, &argc, &arg, NULL, NULL);
  if (argc > 0) napi_get_value_double(env, arg, &promptSeconds);

  napi_deferred deferred;
  napi_value promise, name;
  napi_threadsafe_function settle;
  if (napi_create_promise(env, &deferred, &promise) != napi_ok ||
      napi_create_string_utf8(env, "mac-location", NAPI_AUTO_LENGTH, &name) != napi_ok ||
      napi_create_threadsafe_function(env, NULL, NULL, name, 0, 1, NULL, NULL,
                                      deferred, Settle, &settle) != napi_ok) {
    napi_throw_error(env, NULL, "mac-location: could not start");
    return NULL;
  }

  dispatch_async(dispatch_get_main_queue(), ^{
    static LWLocator *locator;
    if (locator == nil) locator = [[LWLocator alloc] init];
    [locator locateWithPromptSeconds:promptSeconds done:^(NSDictionary *result) {
      void *data = (__bridge_retained void *)result;
      napi_status status = napi_call_threadsafe_function(settle, data, napi_tsfn_nonblocking);
      if (status != napi_ok) CFRelease(data);  // Settle() will not get it.
      // napi_closing (Node is shutting down) has released it already, and it
      // may be gone: the N-API documentation rules out any further use.
      if (status != napi_closing) napi_release_threadsafe_function(settle, napi_tsfn_release);
    }];
  });
  return promise;
}

NAPI_MODULE_INIT() {
  napi_value locate;
  if (napi_create_function(env, "locate", NAPI_AUTO_LENGTH, Locate, NULL, &locate) != napi_ok ||
      napi_set_named_property(env, exports, "locate", locate) != napi_ok) {
    return NULL;
  }
  return exports;
}
