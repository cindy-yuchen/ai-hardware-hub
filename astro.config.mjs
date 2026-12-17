// @ts-check
import { defineConfig } from 'astro/config';

// https://astro.build/config
export default defineConfig({
  site: 'https://cindy-yuchen.github.io',
  base: '/ai-hardware-hub/',
  build: {
    format: 'directory',
  },
});
