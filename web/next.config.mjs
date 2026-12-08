/** @type {import('next').NextConfig} */
// NEXT_DIST_DIR lets a second dev server (e.g. the e2e one on :3001) run beside the usual one without sharing .next
export default { output: "standalone", distDir: process.env.NEXT_DIST_DIR || ".next" };
