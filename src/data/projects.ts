// All portfolio content lives here. Edit this file to add projects, links and photos;
// the layout picks everything up automatically.
//
// Anything set to `null` or pointing at /images/placeholder.svg is a placeholder
// still waiting for real content.

/** The three sections of the page. */
export type World = 'software' | 'hardware' | 'gamedev';

export interface ProjectLink {
  label: string;
  /** `null` renders a disabled "coming soon" button. */
  href: string | null;
}

/**
 * Every project has the same shape, so every card looks the same:
 * collapsed it shows date, title, summary, tags and links; clicking it
 * expands to show the role and the highlights.
 */
export interface Project {
  world: World;
  title: string;
  /** When it was made / started, e.g. 'Oct 2026 – present'. Leave out if unknown. */
  date?: string;
  /** One or two sentences, always visible. */
  summary: string;
  /** Shown when expanded, e.g. 'Project Lead / Software Developer'. */
  role?: string;
  /** Shown when expanded, as bullet points. */
  highlights: string[];
  /** Keep to the 3–4 most important. */
  tags: string[];
  /** Small badges on the image, e.g. events the project was shown at. */
  badges?: string[];
  image: {
    src: string;
    alt: string;
    /** 'contain' shows the whole image (letterboxed) instead of cropping it. */
    fit?: 'cover' | 'contain';
    /** Background behind a 'contain' image. */
    bg?: string;
  };
  links: ProjectLink[];
  /** Renders a small "coming soon" card instead of a full project card. */
  comingSoon?: boolean;
}

export const PLACEHOLDER_IMAGE = '/images/placeholder.svg';

export const projects: Project[] = [
  // ── Software ─────────────────────────────────────────────────────
  {
    world: 'software',
    title: 'Jarvis Desk',
    date: 'Oct 2026 – present',
    summary:
      'An interactive desk surface: a projector draws on the desk, an overhead webcam tracks your hand and the objects on it, and an Arduino runs the buttons and knob.',
    role: 'FocusedAI internship project',
    highlights: [
      'Put a mug down and a ring appears around it; wave your hand and a ball of light bounces away',
      'Hand tracking with MediaPipe, mapped onto the desk with a four-corner calibration',
      'Finds any object placed on the desk by comparing against a photo of the empty desk, ignoring hands and shadows',
      'Arduino buttons and knob stream to a Python bridge that pushes live updates to the projected page',
    ],
    tags: ['Python', 'OpenCV', 'MediaPipe', 'Arduino'],
    image: { src: '/images/jarvis.jpg', alt: 'Jarvis Desk projecting a clock onto the wall above the desk' },
    links: [
      { label: 'GitHub', href: 'https://github.com/InnerDevTech/PilotProgram/tree/Jarvis-Desk' },
      {
        label: 'Materials & comparison',
        href: 'https://docs.google.com/spreadsheets/d/1zyVNDAq4sJNx2ZJtrCV-_TnrqvFWZeP3eRLLsNNlqtw/edit?gid=1006#gid=1006',
      },
    ],
  },
  {
    world: 'software',
    title: 'Next build',
    date: 'In progress',
    summary: 'Something new is on the workbench. Check back soon.',
    highlights: [],
    tags: [],
    image: { src: PLACEHOLDER_IMAGE, alt: '' },
    links: [],
    comingSoon: true,
  },

  // ── Hardware + Software ──────────────────────────────────────────
  {
    world: 'hardware',
    title: 'Roverdrive',
    date: '2025 – present', // TODO: confirm start date
    summary:
      'A programmable robotic rover with a Bluetooth mobile app: a hands-on coding kit where you program a real robot with drag-and-drop blocks.',
    role: 'Project Lead / Software Developer',
    highlights: [
      'Led development of a team-built robotic rover with mobile app control and interactive features',
      'Designed user control systems and structured learning-based modes',
      'Coordinated team workflow, testing, and iterative improvements under deadlines',
      'Demoed at Open Sauce 2025 and 2026, presenting to public attendees and makers',
    ],
    tags: ['Robotics', 'Bluetooth', 'Mobile app'],
    badges: ['Open Sauce 2025', 'Open Sauce 2026'],
    image: { src: '/images/roverdrive-app.jpg', alt: 'The Roverdrive app home screen', fit: 'contain', bg: '#1c2b45' },
    links: [{ label: 'Explore Roverdrive', href: 'https://roverdrive.app/' }],
  },
  {
    world: 'hardware',
    title: 'Next build',
    date: 'In progress',
    summary: 'Something new is on the workbench. Check back soon.',
    highlights: [],
    tags: [],
    image: { src: PLACEHOLDER_IMAGE, alt: '' },
    links: [],
    comingSoon: true,
  },

  // ── Game Dev ─────────────────────────────────────────────────────
  {
    world: 'gamedev',
    title: 'Build a Monster Truck',
    role: 'Team project · Developer, designer & builder',
    date: 'Nov 2025 – present',
    summary:
      'My main Roblox game: stack blocks, wheels and engines into a monster truck, then launch it through obstacles and smash everything in your way.',
    highlights: [
      'Physics-based building: blocks, wheels and engines combine into a drivable truck',
      'Launch runs across Beach, Desert, Snow and more',
      'Earn cash for every meter traveled to upgrade and go farther',
      'Built with a small team where every developer pitched in across code, design and building',
      'Published by Rusty Crusty Games',
    ],
    tags: ['Roblox', 'Luau', 'Physics'],
    image: { src: '/images/games/build-a-monster-truck.jpg', alt: 'Build a Monster Truck: a $1 go-kart next to a $2,483,917 monster truck smashing through blocks' },
    links: [{ label: 'Play on Roblox', href: 'https://www.roblox.com/games/121807425542434/Build-a-Monster-Truck' }],
  },
  {
    world: 'gamedev',
    title: 'Build A Boat RNG',
    role: 'Team project · Developer, designer & builder',
    date: 'Feb 2025',
    summary:
      'A randomized boat builder: every stage you roll random blocks and build the best boat you can from them.',
    highlights: [
      'Roll random blocks each stage and build from what you get',
      'Engines for speed and cargo to haul for cash',
      'Team up with friends',
      'Built with a small team where every developer pitched in across code, design and building',
    ],
    tags: ['Roblox', 'Luau', 'RNG'],
    image: { src: '/images/games/build-a-boat-rng.jpg', alt: 'Build A Boat RNG thumbnail' },
    links: [{ label: 'Play on Roblox', href: 'https://www.roblox.com/games/134866385482497/Build-A-Boat-RNG' }],
  },
  {
    world: 'gamedev',
    title: 'Cookie Valley',
    role: 'Team project · FBLA Computer Game & Simulation Programming',
    date: '2025',
    summary:
      "A Roblox world where you try out different careers (farmer, delivery driver, warehouse worker and baker) and do each job's tasks to see what the work is really like.",
    highlights: [
      "Built for FBLA's 2025 Computer Game & Simulation Programming event and won 1st place at regionals",
      'The prompt: career mini-worlds with realistic job scenarios and skill-based challenges for each profession',
      'Four careers to try (farmer, delivery driver, warehouse worker, baker), each with its own tasks',
      'Designed so players discover what each job involves and the skills it takes',
    ],
    tags: ['Roblox', 'Luau', 'FBLA'],
    badges: ['1st place · FBLA Regionals'],
    image: { src: '/images/games/cookie-valley.webp', alt: 'Cookie Valley game art: a pink cookie truck', fit: 'contain', bg: '#bfe3a5' }, // TODO: a larger image would look sharper
    links: [{ label: 'Play on Roblox', href: 'https://www.roblox.com/games/70495557341538/Cookie-Valley' }],
  },
  // Cyclopath: hidden for now. To bring it back, uncomment this and re-add its cover
  // image (from https://tristanitoh.itch.io/cyclopath) as public/images/games/cyclopath.jpg.
  // {
  //   world: 'gamedev',
  //   title: 'Cyclopath',
  //   // date: '', // TODO
  //   summary: 'Race a bike around a track and time your clicks to keep a streak going.',
  //   highlights: [
  //     "Made for Godot Wild Jam #90 and Hack Club's Campfire flagship",
  //     'Rhythm-style controls: left and right clicks hit the blue and red bars while the mouse steers',
  //     'Plays right in the browser',
  //   ],
  //   tags: ['Godot', 'GDScript', 'Game jam'],
  //   badges: ['Godot Wild Jam #90', 'Hack Club Campfire'],
  //   image: { src: '/images/games/cyclopath.jpg', alt: 'Cyclopath gameplay: a bike on a track with timing bars' },
  //   links: [{ label: 'Play on itch.io', href: 'https://tristanitoh.itch.io/cyclopath' }],
  // },
  {
    world: 'gamedev',
    title: 'Small Scale Operation',
    date: 'Aug 2024',
    summary: 'A puzzle game about growing a tiny underground business into a major operation, one task at a time.',
    highlights: [
      'Made for GMTK Game Jam 2024 (theme: "Built to Scale")',
      'Complete tasks without slipping up to scale your setup',
      'Downloadable Windows build',
    ],
    tags: ['Godot', 'GDScript', 'Game jam'],
    badges: ['GMTK Game Jam 2024'],
    image: { src: '/images/games/small-scale-operation.jpg', alt: 'Small Scale Operation title art' },
    links: [{ label: 'Play on itch.io', href: 'https://tristanitoh.itch.io/small-scale-operation' }],
  },
];

// ── Sections ───────────────────────────────────────────────────────
export const worlds: { id: World; name: string; navName: string; tagline: string }[] = [
  { id: 'software', name: 'Software', navName: 'Software', tagline: 'Code that sees, tracks and reacts.' },
  { id: 'hardware', name: 'Hardware + Software', navName: 'Hardware', tagline: 'Things you can pick up and program.' },
  { id: 'gamedev', name: 'Game Dev', navName: 'Game Dev', tagline: 'Games built to be played.' },
];

// ── About ──────────────────────────────────────────────────────────
export const about = {
  name: 'Tristan Itoh',
  tagline: ['Student.', 'Maker.', 'Engineer-in-progress.'],
  bio: 'I design, code, and build real projects end to end, and I document how I did it. Next up: computer engineering in college, and turning the things I make into a business.',
  photo: { src: '/images/me.jpg', alt: 'Tristan sitting behind a big orange Among Us-style robot at an event booth' },
  /** File in public/. The button turns on automatically when the file exists. */
  resume: '/Tristan-Itoh-Resume.pdf',
};

// ── Tech stack orbits ──────────────────────────────────────────────
// Shown as Magic UI Orbiting Circles next to each section heading. `icon` is a
// Simple Icons slug (https://simpleicons.org); leave it out to show `short` text
// in the circle instead. The first half orbits on the inner ring, the rest on the
// outer ring. TODO: adjust to your real stack.
export interface StackItem {
  name: string;
  icon?: string;
  short?: string;
  /** Text / background colors for a `short` circle (e.g. Photoshop's "Ps"). */
  color?: string;
  bg?: string;
}

export const stacks: Record<World, StackItem[]> = {
  software: [
    { name: 'Python', icon: 'python' },
    { name: 'OpenCV', icon: 'opencv' },
    { name: 'MediaPipe', icon: 'mediapipe' },
    { name: 'JavaScript', icon: 'javascript' },
    { name: 'HTML', icon: 'html5' },
    { name: 'Git', icon: 'git' },
  ],
  hardware: [
    { name: 'Arduino', icon: 'arduino' },
    { name: 'Flutter', icon: 'flutter' },
    { name: 'Supabase', icon: 'supabase' },
    { name: 'C++', icon: 'cplusplus' },
    { name: 'Bluetooth', icon: 'bluetooth' },
    { name: '3D printing', short: '3D' },
    { name: 'Onshape (CAD)', short: 'Onshape' },
  ],
  gamedev: [
    { name: 'Roblox Studio', icon: 'robloxstudio' },
    { name: 'Luau', icon: 'lua' },
    { name: 'Godot', icon: 'godotengine' },
    { name: 'GDScript', short: 'GD' },
    { name: 'Photoshop', short: 'Ps', color: '#31a8ff', bg: '#001e36' },
  ],
};

// ── Skills ─────────────────────────────────────────────────────────
// The "skills" list at the bottom uses the same tech as the orbits above.
export const skills: Record<World, string[]> = {
  software: stacks.software.map((t) => t.name),
  hardware: stacks.hardware.map((t) => t.name),
  gamedev: stacks.gamedev.map((t) => t.name),
};

// ── Contact (TODO: fill in) ────────────────────────────────────────
export type ContactIcon = 'email' | 'github' | 'linkedin' | 'instagram';

export const contacts: (ProjectLink & { icon: ContactIcon })[] = [
  { label: 'Email', icon: 'email', href: 'mailto:itohtristan@gmail.com' },
  { label: 'GitHub', icon: 'github', href: 'https://github.com/TristanItoh' },
  { label: 'LinkedIn', icon: 'linkedin', href: 'https://www.linkedin.com/in/tristan-itoh/' },
  { label: 'Instagram', icon: 'instagram', href: 'https://www.instagram.com/tristan.itoh/' },
];
