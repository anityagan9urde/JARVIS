// Where the corner eye should look, from where the owner's face sits in the webcam picture.
// Pure, so it can be tested without a browser.

export function gazeFor(look: { x: number; y: number } | null): { x: number; y: number } | null {
  if (!look) return null
  // The eye sits at the bottom right of the screen and the owner sits in front of it, up and to the left.
  // The camera's picture is not mirrored: moving to your right moves your face left in the picture.
  const x = Math.max(-1, Math.min(1, -0.55 + (0.5 - look.x) * 0.9))
  const y = Math.max(-1, Math.min(1, -0.4 + (look.y - 0.5) * 0.6))
  return { x: Number(x.toFixed(3)), y: Number(y.toFixed(3)) }
}
