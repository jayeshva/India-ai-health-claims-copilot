import { useEffect, useState } from 'react'

/** True once the sentinel element scrolls under the 48px top nav (the sticky identity bar then compacts). */
export function useStuck(enabled = true) {
  const [sentinel, setSentinel] = useState<HTMLDivElement | null>(null)
  const [stuck, setStuck] = useState(false)
  useEffect(() => {
    if (!sentinel || !enabled) return
    const io = new IntersectionObserver(([e]) => setStuck(!e.isIntersecting), { rootMargin: '-48px 0px 0px 0px' })
    io.observe(sentinel)
    return () => io.disconnect()
  }, [sentinel, enabled])
  return { setSentinel, stuck }
}
