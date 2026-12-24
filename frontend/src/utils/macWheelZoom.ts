import L from 'leaflet';

// Wheel zoom for macOS, in place of Leaflet's own.
//
// Leaflet adds up the wheel events of each 60 ms and zooms by at least one
// level for every batch. That suits Windows, where a notch is one event. macOS
// turns a notch or a swipe into a run of events that slows down gradually, so
// one gesture spanned several batches and zoomed several levels.
//
// Here a gesture zooms one level at once, and more only if it keeps going.

/** Events closer together than this belong to the same gesture. */
const GESTURE_GAP_MS = 180;
/** An animation takes 250 ms. One whose end was never reported must not block
 *  the wheel for good. */
const ANIMATION_MAX_MS = 1000;
/** Scrolling, in pixels, for each further level of the same gesture. */
const SCROLL_PX_PER_LEVEL = 300;
/** A trackpad pinch arrives as ctrl+wheel, with much smaller numbers. */
const PINCH_PX_PER_LEVEL = 40;

export function installMacWheelZoom(map: L.Map): void {
  let lastEventAt = -Infinity;
  let direction = 0;
  let pinching = false;
  let distance = 0;

  // Leaflet ignores a zoom while the previous one is still being animated.
  // Scrolling meanwhile adds up; a new gesture gets its level afterwards.
  let animatingSince = -Infinity;
  let queued = 0;
  let at = L.point(0, 0);

  const zoomQueued = () => {
    const levels = queued;
    queued = 0;
    const zoom = Math.min(map.getMaxZoom(), Math.max(map.getMinZoom(), map.getZoom() + levels));
    if (zoom === map.getZoom()) return;
    map.stop();
    map.setZoomAround(at, zoom);
  };

  map.on('zoomstart', () => { animatingSince = performance.now(); });
  map.on('zoomend', () => {
    animatingSince = -Infinity;
    // Not from inside the event: Leaflet has more to do after it.
    if (queued) setTimeout(zoomQueued, 0);
  });
  map.on('unload', () => { queued = 0; });

  L.DomEvent.on(map.getContainer(), 'wheel', (event) => {
    const e = event as WheelEvent;
    L.DomEvent.stop(e);
    if (!e.deltaY) return;

    const now = performance.now();
    const newGesture = Math.sign(e.deltaY) !== direction || e.ctrlKey !== pinching
      || now - lastEventAt > GESTURE_GAP_MS;
    lastEventAt = now;
    direction = Math.sign(e.deltaY);
    pinching = e.ctrlKey;
    // deltaMode 1 counts lines instead of pixels.
    const moved = Math.abs(e.deltaY) * (e.deltaMode === 1 ? 20 : 1);
    distance = newGesture ? moved : distance + moved;

    const enough = pinching
      ? distance >= PINCH_PX_PER_LEVEL
      : newGesture || distance >= SCROLL_PX_PER_LEVEL;
    const animating = now - animatingSince < ANIMATION_MAX_MS;
    if (!enough || (animating && !newGesture)) return;

    distance = 0;
    at = map.mouseEventToContainerPoint(e);
    queued -= direction;
    if (!animating) zoomQueued();
  });
}
