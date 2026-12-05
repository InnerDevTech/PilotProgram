# PilotProgram — Student Portfolio

High School Pilot Program. This branch (`StudentPortfolio`) holds my portfolio website, built with [Astro](https://astro.build).

## Getting started

Requires Node.js 22+.

```sh
npm install      # install dependencies
npm run dev      # start dev server at http://localhost:4321
npm run build    # build the production site to ./dist/
npm run preview  # preview the production build locally
```

## Project structure

```
src/data/projects.ts   ALL content: projects, bio, tech stacks, skills, contact links. Edit this.
src/pages/index.astro  the single page: intro, Software, Hardware + Software, Game Dev, ending
src/components/        ProjectCard, WorldSection, TechOrbit, Cursor, ContactLinks, ...
src/components/ui/     Magic UI components (smooth-cursor, kinetic-text, orbiting-circles)
src/lib/utils.ts       `cn()` helper used by Magic UI / shadcn components
src/styles/global.css  Tailwind import + design system + per-section colors, patterns, fonts
src/scripts/worlds.ts  smooth scroll (Lenis), custom scrollbar, section tracking, card expand
public/images/         images (placeholder.svg until real photos are added)
docs/portfolio-prompt.md  the design brief the site was built from
```

To add a project, add an entry to `projects` in `src/data/projects.ts` with
`world: 'software' | 'hardware' | 'gamedev'`. Links set to `null` show as "soon".

### Adding more Magic UI components

The project is set up for the shadcn CLI (`components.json`, `@/` path alias,
Tailwind v4, React):

```sh
npx shadcn@latest add @magicui/<component-name>
```

### Before going live

Set the site's real address in `astro.config.mjs` (e.g. `site: 'https://example.com'`).
Link previews (`public/og-image.jpg`) need a full URL to show up in iMessage,
LinkedIn, Discord, etc.; until `site` is set, the preview image uses a relative path.
