// After a redeploy, a tab opened earlier asks for page code (a chunk) that no longer exists.
// One reload fetches the new index.html and its chunks. The path that was reloaded is kept in
// sessionStorage, so a chunk that still fails after the reload shows the message instead of looping.
const RELOAD_KEY = 'valyou-chunk-reload'
const CHUNK_ERROR = /dynamically imported module|Importing a module script failed|error loading dynamically imported module/i

export function readKey(): string | null {
  try {
    return sessionStorage.getItem(RELOAD_KEY)
  } catch {
    return null
  }
}

export function writeKey(value: string | null) {
  try {
    if (value === null) sessionStorage.removeItem(RELOAD_KEY)
    else sessionStorage.setItem(RELOAD_KEY, value)
  } catch {
    /* storage unavailable */
  }
}

export function isChunkError(error: unknown): boolean {
  return error instanceof Error && CHUNK_ERROR.test(error.message)
}

/** Reloads the page once per path for a stale chunk. Returns false when this path already had its reload. */
export function reloadForChunk(): boolean {
  const path = window.location.pathname
  if (readKey() === path) return false
  writeKey(path)
  // Without working storage the guard cannot stop a loop, so show the message instead.
  if (readKey() !== path) return false
  window.location.reload()
  return true
}
