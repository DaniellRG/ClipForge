// Pixels per frame to scroll the timeline when a drag reaches its left or right edge (0 away from the edges).
// `left` is where the scrollable area starts (after the track headers), `right` where it ends.
export function edgeScrollSpeed(x, left, right, edge = 56, max = 45) {
  if (x > right - edge) return Math.min(max, (x - (right - edge)) / 2 + 5);
  if (x < left + edge) return -Math.min(max, ((left + edge) - x) / 2 + 5);
  return 0;
}
