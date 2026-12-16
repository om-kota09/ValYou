import { useEffect, useSyncExternalStore } from 'react'

// The page's own title (a player's name, the players on Compare), set by the page once its data has
// loaded. App reads it through a store rather than each side writing document.title, because a
// child's effect runs before its parent's: App would otherwise overwrite the page's title.
let override: string | null = null
const listeners = new Set<() => void>()

function publish(next: string | null) {
  if (next === override) return
  override = next
  listeners.forEach((l) => l())
}

function subscribe(l: () => void) {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

/** The full tab title for these parts: 'Nikola Jokic · 2026-27 · NBA · ValYou'. */
export function joinTitle(...parts: string[]): string {
  return [...parts, 'ValYou'].join(' · ')
}

/**
 * Give the current page its own tab title. Pass null or an empty part while the data is loading:
 * the page then keeps the generic title for its address.
 */
export function useTitle(...parts: (string | number | null | undefined)[]) {
  const ready = parts.every((p) => p !== null && p !== undefined && p !== '')
  const title = ready ? joinTitle(...parts.map(String)) : null
  useEffect(() => {
    if (title === null) return
    publish(title)
    return () => {
      if (override === title) publish(null)
    }
  }, [title])
}

/** The tab title: the page's own if it set one, otherwise `fallback`. Writes document.title and returns it. */
export function usePageTitle(fallback: string): string {
  const own = useSyncExternalStore(subscribe, () => override)
  const title = own ?? fallback
  useEffect(() => {
    document.title = title
  }, [title])
  return title
}
