// Tech stack for one section, shown with Magic UI's Orbiting Circles.
// Rendered to static HTML at build time (no client JS): the orbit is pure CSS.

import * as simpleIcons from "simple-icons"

import { OrbitingCircles } from "@/components/ui/orbiting-circles"
import type { StackItem, World } from "@/data/projects"

type SimpleIcon = { title: string; hex: string; path: string }

function lookup(slug: string): SimpleIcon | undefined {
  const key = "si" + slug.charAt(0).toUpperCase() + slug.slice(1)
  return (simpleIcons as unknown as Record<string, SimpleIcon>)[key]
}

function StackIcon({ item }: { item: StackItem }) {
  const icon = item.icon ? lookup(item.icon) : undefined
  return (
    <span
      className="orbit-icon"
      title={item.name}
      style={{ background: item.bg, color: item.color }}
    >
      {icon ? (
        <svg viewBox="0 0 24 24" role="img" aria-label={item.name}>
          <path d={icon.path} fill={`#${icon.hex}`} />
        </svg>
      ) : (
        <span
          className={`orbit-icon__text${(item.short ?? item.name).length > 3 ? " orbit-icon__text--small" : ""}`}
          aria-label={item.name}
        >
          {item.short ?? item.name}
        </span>
      )}
    </span>
  )
}

/** Simple glyph for the middle of each orbit. */
function CenterGlyph({ world }: { world: World }) {
  const common = {
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  }
  if (world === "software") {
    return (
      <svg {...common}>
        <path d="M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14" />
      </svg>
    )
  }
  if (world === "hardware") {
    return (
      <svg {...common}>
        <rect x="6" y="6" width="12" height="12" rx="2" />
        <rect x="9.5" y="9.5" width="5" height="5" rx="1" />
        <path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3" />
      </svg>
    )
  }
  return (
    <svg {...common}>
      <path d="M6 9h12a3 3 0 0 1 3 3v2.5a2.5 2.5 0 0 1-4.6 1.4L15 14H9l-1.4 1.9A2.5 2.5 0 0 1 3 14.5V12a3 3 0 0 1 3-3z" />
      <path d="M8 11v2M7 12h2M15.5 11.5h.01M17.5 12.5h.01" />
    </svg>
  )
}

export function TechOrbit({ world, items, label }: { world: World; items: StackItem[]; label: string }) {
  const half = Math.ceil(items.length / 2)
  const inner = items.slice(0, half)
  const outer = items.slice(half)

  return (
    <div className="orbit" role="img" aria-label={`${label} tech stack: ${items.map((i) => i.name).join(", ")}`}>
      <div className="orbit__center">
        <CenterGlyph world={world} />
      </div>
      <OrbitingCircles iconSize={46} radius={72} duration={22}>
        {inner.map((item) => (
          <StackIcon key={item.name} item={item} />
        ))}
      </OrbitingCircles>
      {outer.length > 0 && (
        <OrbitingCircles iconSize={46} radius={128} duration={30} reverse>
          {outer.map((item) => (
            <StackIcon key={item.name} item={item} />
          ))}
        </OrbitingCircles>
      )}
    </div>
  )
}
