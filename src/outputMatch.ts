// Picks an audio output device from a spoken or typed name such as "USB speakers".
// Pure logic, so it can be tested without a browser.

export type OutputDevice = { deviceId: string; label: string }

function words(text: string): string[] {
  return text.toLowerCase().match(/[a-z0-9]+/g) ?? []
}

const FILLER = new Set(['the', 'my', 'a', 'to', 'on', 'through', 'device', 'output', 'audio', 'please'])
const SYNONYMS: Record<string, string[]> = {
  headphones: ['headphone', 'headset', 'earphone', 'earphones'],
  headphone: ['headphones', 'headset', 'earphone'],
  speakers: ['speaker'],
  speaker: ['speakers'],
  monitor: ['display', 'hdmi', 'nvidia'],
  tv: ['hdmi', 'display'],
}

export function matchOutput(devices: OutputDevice[], wanted: string): OutputDevice | null {
  const target = wanted.trim().toLowerCase()
  if (!target || devices.length === 0) return null
  const byId = devices.find((device) => device.deviceId === wanted.trim())
  if (byId) return byId
  if (target === 'default' || target === 'system default') {
    return devices.find((device) => device.deviceId === 'default') ?? devices[0]
  }
  const exact = devices.find((device) => device.label.toLowerCase() === target)
  if (exact) return exact
  const containing = devices.filter((device) => device.label.toLowerCase().includes(target))
  if (containing.length === 1) return containing[0]

  const wantedWords = words(target).filter((word) => !FILLER.has(word))
  if (wantedWords.length === 0) return null
  let best: OutputDevice | null = null
  let bestScore = 0
  let tied = false
  for (const device of devices) {
    if (device.deviceId === 'default' || device.deviceId === 'communications') continue
    const labelWords = new Set(words(device.label))
    let score = 0
    for (const word of wantedWords) {
      if (labelWords.has(word)) score += 2
      else if ((SYNONYMS[word] ?? []).some((other) => labelWords.has(other))) score += 1
      else if ([...labelWords].some((labelWord) => labelWord.startsWith(word) || word.startsWith(labelWord))) score += 1
    }
    if (score > bestScore) {
      best = device
      bestScore = score
      tied = false
    } else if (score === bestScore && score > 0) {
      tied = true
    }
  }
  return bestScore > 0 && !tied ? best : null
}
