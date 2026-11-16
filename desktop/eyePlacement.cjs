// Where the corner eye sits: bottom right of the work area, never outside it.

function place(workArea, size, margin) {
  const x = workArea.x + workArea.width - size.width - margin
  const y = workArea.y + workArea.height - size.height - margin
  return { x: Math.round(Math.max(workArea.x, x)), y: Math.round(Math.max(workArea.y, y)) }
}

module.exports = { place }
