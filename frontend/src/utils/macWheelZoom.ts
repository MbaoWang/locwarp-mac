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
/** Leaflet ignores a zoom while the previous one is still animating (250 ms). */
const MIN_INTERVAL_MS = 300;
/** Scrolling, in pixels, for each further level of the same gesture. */
const SCROLL_PX_PER_LEVEL = 300;
/** A trackpad pinch arrives as ctrl+wheel, with much smaller numbers. */
const PINCH_PX_PER_LEVEL = 40;

export function installMacWheelZoom(map: L.Map): void {
  let lastEventAt = -Infinity;
  let lastZoomAt = -Infinity;
  let direction = 0;
  let distance = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  map.on('unload', () => clearTimeout(timer));

  const zoomOneLevel = (at: L.Point, towards: number) => {
    const zoom = Math.min(map.getMaxZoom(), Math.max(map.getMinZoom(), map.getZoom() + towards));
    if (zoom === map.getZoom()) return;
    lastZoomAt = performance.now();
    map.stop();
    map.setZoomAround(at, zoom);
  };

  L.DomEvent.on(map.getContainer(), 'wheel', (event) => {
    const e = event as WheelEvent;
    L.DomEvent.stop(e);
    if (!e.deltaY) return;

    const now = performance.now();
    const newGesture = Math.sign(e.deltaY) !== direction || now - lastEventAt > GESTURE_GAP_MS;
    lastEventAt = now;
    direction = Math.sign(e.deltaY);
    // deltaMode 1 counts lines instead of pixels.
    const moved = Math.abs(e.deltaY) * (e.deltaMode === 1 ? 20 : 1);
    distance = newGesture ? moved : distance + moved;

    const enough = e.ctrlKey
      ? distance >= PINCH_PX_PER_LEVEL
      : newGesture || distance >= SCROLL_PX_PER_LEVEL;
    if (!enough) return;

    const wait = lastZoomAt + MIN_INTERVAL_MS - now;
    const at = map.mouseEventToContainerPoint(e);
    const towards = -direction;
    if (wait <= 0) {
      distance = 0;
      zoomOneLevel(at, towards);
    } else if (newGesture) {
      // The next notch of a quickly turned wheel: do it when the map is ready.
      clearTimeout(timer);
      timer = setTimeout(() => zoomOneLevel(at, towards), wait);
    }
  });
}
