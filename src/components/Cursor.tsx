// Site-wide Magic UI Smooth Cursor.
// - Hides the native cursor only on devices with a real mouse/trackpad.
// - Drives the Kinetic Text headings: the letter under the *smooth* cursor (not
//   the real mouse) gets the `k-hot` class, which makes it swell. Rechecked on
//   scroll too, since the page moves under a cursor that's standing still.

import { useCallback, useEffect, useRef } from "react"

import { SmoothCursor } from "@/components/ui/smooth-cursor"

const DESKTOP_POINTER_QUERY = "(any-hover: hover) and (any-pointer: fine)"

export default function Cursor() {
  const pos = useRef<{ x: number; y: number } | null>(null)
  const hot = useRef<Element | null>(null)

  const updateHot = useCallback(() => {
    const p = pos.current
    const el = p ? document.elementFromPoint(p.x, p.y) : null
    const letter = el?.closest(".kinetic__letter") ?? null
    if (letter === hot.current) return
    hot.current?.classList.remove("k-hot")
    letter?.classList.add("k-hot")
    hot.current = letter
  }, [])

  const onMove = useCallback(
    (x: number, y: number) => {
      pos.current = { x, y }
      updateHot()
    },
    [updateHot]
  )

  useEffect(() => {
    const mq = window.matchMedia(DESKTOP_POINTER_QUERY)
    const sync = () => document.documentElement.classList.toggle("smooth-cursor", mq.matches)
    sync()
    mq.addEventListener("change", sync)

    // Cursor left the window: let go of the hot letter.
    const leave = () => {
      pos.current = null
      updateHot()
    }
    document.documentElement.addEventListener("pointerleave", leave)
    window.addEventListener("scroll", updateHot, { passive: true })

    return () => {
      mq.removeEventListener("change", sync)
      document.documentElement.removeEventListener("pointerleave", leave)
      window.removeEventListener("scroll", updateHot)
      document.documentElement.classList.remove("smooth-cursor")
    }
  }, [updateHot])

  return <SmoothCursor onMove={onMove} />
}
