// Magic UI: Kinetic Text (https://magicui.design/docs/components/kinetic-text)
//
// Changes from the original:
// 1. Letters are grouped into per-word wrappers that don't break, so long
//    headings ("Hardware + Software") wrap between words instead of mid-word on
//    narrow screens. Spaces are non-breaking so they keep their width.
// 2. The effect follows the Smooth Cursor instead of the real mouse: every
//    `:hover` in the original is replaced by a `.k-hot` class, which
//    src/components/Cursor.tsx puts on whichever letter the smooth cursor is over.
// 3. The weights are CSS variables (defaults = the original 300 / 400 / 600 / 900),
//    so a heading can rest at a heavier weight: set --k-base, --k-far, --k-near
//    and --k-hot on it (see .card__title in global.css).

import React from "react"

import { cn } from "@/lib/utils"

type As = "h1" | "h2" | "h3" | "h4" | "h5" | "h6" | "p" | "span"

type KineticTextProps = React.HTMLAttributes<HTMLElement> & {
  text: string
  as?: As
}

const LETTER_CLASS =
  "kinetic__letter [will-change:font-weight,-webkit-text-stroke-width,padding] [-webkit-text-stroke-color:transparent] [-webkit-text-stroke-width:var(--text-stroke-width)] [transition:font-weight_0.4s,_-webkit-text-stroke-color_0.4s,_padding_0.4s] [&.k-hot]:[padding-inline:var(--hover-padding)] [&.k-hot]:[font-weight:var(--k-hot,900)] [&.k-hot]:[-webkit-text-stroke-color:currentcolor] [&.k-hot]:[-webkit-text-stroke-width:calc(var(--text-stroke-width)*2)] has-[+span+span.k-hot]:[font-weight:var(--k-far,400)] has-[+span.k-hot]:[padding-inline:var(--hover-padding)] has-[+span.k-hot]:[font-weight:var(--k-near,600)] [.k-hot+&]:[padding-inline:var(--hover-padding)] [.k-hot+&]:[font-weight:var(--k-near,600)] [.k-hot+span+&]:[font-weight:var(--k-far,400)]"

export function KineticText({
  text,
  as: Tag = "h1",
  className = "",
  style,
  ...rest
}: KineticTextProps) {
  const mergedStyle = {
    "--hover-padding": "calc(1em / 12)",
    "--text-stroke-width": "calc(1em * 125 / 6000)",
    ...(style as React.CSSProperties | undefined),
  } as React.CSSProperties

  const words = text.split(" ")

  return (
    <Tag
      {...rest}
      className={cn("kinetic flex flex-wrap [font-weight:var(--k-base,300)]", className)}
      style={mergedStyle}
    >
      {words.map((word, w) => (
        <span key={w} aria-hidden="true" className="kinetic__word inline-flex whitespace-nowrap">
          {word.split("").map((letter, i) => (
            <span key={i} className={LETTER_CLASS}>
              {letter}
            </span>
          ))}
          {w < words.length - 1 && <span className={LETTER_CLASS}>{" "}</span>}
        </span>
      ))}
      <span className="sr-only">{text}</span>
    </Tag>
  )
}
