import { useSyncExternalStore } from 'react'

import { isSpeaking, onSpeaking } from './voice'

/** True while JARVIS is talking. */
export function useSpeaking(): boolean {
  return useSyncExternalStore(onSpeaking, isSpeaking)
}
