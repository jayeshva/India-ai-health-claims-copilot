export type ThemeId = 'console' | 'night'
export const THEMES: { id: ThemeId; name: string; note: string; swatch: [string, string, string] }[] = [
  { id: 'console', name: 'Console', note: 'Soft grey with healthcare teal', swatch: ['#E8EFEE', '#F4F7F7', '#0F766E'] },
  { id: 'night', name: 'Espresso night', note: 'Dark, low glare', swatch: ['#14110F', '#1C1815', '#E3C096'] },
]
const KEY = 'theme.v2'   // bumped when the default look changes, so old picks fall back to it
export function storedTheme(): ThemeId {
  const t = localStorage.getItem(KEY) as ThemeId | null
  return THEMES.some(x => x.id === t) ? t! : 'console'
}
export function applyTheme(t: ThemeId) {
  localStorage.setItem(KEY, t)
  if (t === 'console') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = t
}
