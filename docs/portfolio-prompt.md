# Portfolio site: design brief (current)

A single-page portfolio for **Tristan Itoh**: high school senior, maker and builder,
heading into computer engineering, with plans to start a business from the things they build.
Audience: mentors, college admissions, employers. Tone: **fun and playful, not sleek
or minimalist**, but simple (no thick outlines or hard offset shadows).

Built with Astro + React islands + Tailwind v4. All content lives in
`src/data/projects.ts`.

## Structure

1. **Intro**: photo, name in lowercase on one line ("tristan itoh"), red/blue/yellow
   bar, "Student. Maker. Engineer-in-progress." pills, short bio, scroll hint.
2. **Software**: dark background, red accent, red dot grid, JetBrains Mono headings
   styled like a terminal prompt (`> Software_`).
3. **Hardware + Software**: blue blueprint grid, wide Archivo headings.
4. **Game Dev**: yellow pixel checkerboard, Pixelify Sans headings.
5. **Ending**: "thanks for scrolling.", skills by section, résumé button, contact
   links with icons (Email, GitHub, LinkedIn, Instagram).

Each section keeps its own color and pattern; the next section starts with a soft
S-curved edge that overlaps the one above (no fade). Body text is Nunito; display
text is Fredoka.

## Project cards

Same shape for every project: image (optional badges), date, title, one-sentence
summary, 3–4 tags, links. Clicking a card expands it to show the role and a
"Highlights" list. Sections without a second project show a small dashed
"In progress · Next build" card.

## Interactive pieces

- **Magic UI Smooth Cursor** replaces the mouse cursor (desktop only).
- **Magic UI Kinetic Text** on big headings and project titles; letters swell under
  the *smooth* cursor. Name, section titles and ending headings rest thin; project
  titles rest bold.
- **Magic UI Orbiting Circles** next to each section heading show that section's
  tech stack (same list feeds the Skills block).
- Lenis smooth scrolling; custom overlay scrollbar (bar only) colored per section;
  fixed pill nav highlighting the current section.
- Respects `prefers-reduced-motion`.
