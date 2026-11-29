// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
	site: 'https://borcioo.github.io',
	base: '/rigger-claude-code',
	integrations: [
		starlight({
			title: 'Rigger',
			logo: { src: './src/assets/rigger-logo.webp' },
			social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/Borcioo/rigger-claude-code' }],
			sidebar: [
				{ slug: 'getting-started' },
				{ slug: 'how-it-works' },
				{ label: 'Plugins', items: [{ autogenerate: { directory: 'plugins' } }] },
				{ slug: 'changelog' },
			],
		}),
	],
});
