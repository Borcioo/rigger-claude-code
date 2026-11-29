// Generates the plugin and changelog pages from the repository's own Markdown, so the site cannot
// drift from it. Runs before `npm run dev` and `npm run build`; everything it writes is git-ignored.
// Exit 1: a plugin without a README, a missing source file or a relative link to nothing.
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, posix, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const siteDir = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const root = resolve(siteDir, '..');
const docsDir = join(siteDir, 'src', 'content', 'docs');
const REPO_URL = 'https://github.com/Borcioo/rigger-claude-code';
const LOGO = 'assets/rigger-logo.webp';

const errors = [];

function readText(path) {
	return readFileSync(join(root, path), 'utf8').replace(new RegExp(`^${String.fromCharCode(0xfeff)}`), '').replace(/\r\n/g, '\n');
}

// Exact-case lookup: GitHub is case-sensitive even where the local file system is not.
function kindOf(path) {
	let current = root;
	for (const part of path.split('/').filter(Boolean)) {
		if (!existsSync(current) || !statSync(current).isDirectory() || !readdirSync(current).includes(part)) return null;
		current = join(current, part);
	}
	return statSync(current).isDirectory() ? 'tree' : 'blob';
}

function absoluteUrl(target, source, isImage) {
	if (target.startsWith('#') || target.startsWith('//') || /^[a-z][a-z0-9+.-]*:/i.test(target)) return target;
	const [, rawPath, suffix] = /^([^?#]*)(.*)$/.exec(target);
	let path = rawPath;
	try {
		path = decodeURIComponent(rawPath);
	} catch {
		// Not percent-encoded: use the text as written.
	}
	const joined = path.startsWith('/') ? posix.normalize(path.slice(1)) : posix.join(posix.dirname(source), path);
	const clean = joined.replace(/\/$/, '').replace(/^\.$/, '');
	const kind = clean === '..' || clean.startsWith('../') ? null : kindOf(clean);
	if (kind === null) {
		errors.push(`${source}: link target not found in the repository: ${target}`);
		return target;
	}
	const raw = isImage && kind === 'blob' && suffix === '' ? '?raw=true' : '';
	// Segment by segment, so a "#" or "?" in a file name stays encoded.
	const encoded = clean.split('/').map(encodeURIComponent).join('/');
	return `${REPO_URL}/${kind}/main/${encoded}${raw}${suffix}`;
}

// A code span (kept as is), an inline link or image, or an HTML href/src attribute.
const INLINE_RE =
	/(`+)(?:(?!\1)[\s\S])+\1|(!?)(\[(?:[^[\]]|\[[^[\]]*\])*\])\(\s*(<[^>\n]*>|(?:[^()\s]|\([^()\s]*\))+)(\s+(?:"[^"]*"|'[^']*'))?\s*\)|(<(?:a|img|source)\b[^>]*?\s(href|src)=)(["'])(.*?)\8/g;
const DEFINITION_RE = /^( {0,3}\[[^\]^]+\]:[ \t]*)(\S+)/gm;

function rewriteProse(text, source) {
	return text
		.replace(INLINE_RE, (match, ticks, bang, label, target, title, tag, attribute, quote, value) => {
			if (ticks) return match;
			if (tag) return `${tag}${quote}${absoluteUrl(value, source, attribute === 'src')}${quote}`;
			const bare = target.startsWith('<') ? target.slice(1, -1) : target;
			// A linked image, [![alt](img)](page), keeps its image inside the label.
			const inner = rewriteProse(label.slice(1, -1), source);
			return `${bang}[${inner}](${absoluteUrl(bare, source, bang === '!')}${title ?? ''})`;
		})
		.replace(DEFINITION_RE, (match, head, target) => head + absoluteUrl(target, source, false));
}

// Rewrites links outside fenced code blocks, one paragraph at a time so a stray backtick stays local.
function rewriteLinks(text, source) {
	const out = [];
	let prose = [];
	let fence = null;
	const flush = () => {
		if (prose.length) out.push(rewriteProse(prose.join('\n'), source));
		prose = [];
	};
	for (const line of text.split('\n')) {
		const marker = /^\s*(`{3,}|~{3,})(.*)$/.exec(line);
		if (fence) {
			out.push(line);
			if (marker && marker[1].startsWith(fence) && marker[2].trim() === '') fence = null;
		} else if (marker && !(marker[1][0] === '`' && marker[2].includes('`'))) {
			flush();
			fence = marker[1];
			out.push(line);
		} else if (line.trim() === '') {
			flush();
			out.push(line);
		} else {
			prose.push(line);
		}
	}
	flush();
	return out.join('\n');
}

function dropTitle(text, source) {
	const match = /^# .*\n+/m.exec(text);
	if (!match || text.slice(0, match.index).includes('\n#')) {
		errors.push(`${source}: no H1 heading`);
		return text;
	}
	return text.slice(0, match.index) + text.slice(match.index + match[0].length);
}

function firstSentence(body) {
	const paragraph = body.split(/\n\s*\n/).find((block) => /^[^#<>|!`~\s-]/.test(block.trim())) ?? '';
	const plain = paragraph
		.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
		.replace(/[`*]/g, '')
		.replace(/\s+/g, ' ')
		.trim()
		// "Opt-in." says nothing about the plugin: describe it with the sentence after.
		.replace(/^Opt-in[^.]*\.\s+(?=\S)/, '');
	return /^.*?[.!?](?=\s|$)/.exec(plain)?.[0] ?? plain;
}

function writePage(path, frontmatter, body) {
	const head = Object.entries(frontmatter).map(([key, value]) => `${key}: ${JSON.stringify(value)}`);
	mkdirSync(dirname(path), { recursive: true });
	writeFileSync(path, `---\n${head.join('\n')}\n---\n\n${body.trim()}\n`, 'utf8');
}

const pages = [];

const pluginsDir = join(root, 'plugins');
const plugins = existsSync(pluginsDir)
	? readdirSync(pluginsDir, { withFileTypes: true })
			.filter((entry) => entry.isDirectory())
			.map((entry) => entry.name)
			.sort()
	: [];
if (plugins.length === 0) errors.push('plugins/: no plugin folders found');

for (const plugin of plugins) {
	const source = `plugins/${plugin}/README.md`;
	if (kindOf(source) !== 'blob') {
		errors.push(`${source}: missing`);
		continue;
	}
	const body = dropTitle(readText(source), source);
	pages.push([
		join(docsDir, 'plugins', `${plugin}.md`),
		{ title: plugin, description: firstSentence(body) },
		rewriteLinks(body, source),
	]);
}

if (kindOf('CHANGELOG.md') !== 'blob') {
	errors.push('CHANGELOG.md: missing');
} else {
	const body = dropTitle(readText('CHANGELOG.md'), 'CHANGELOG.md');
	pages.push([
		join(docsDir, 'changelog.md'),
		{ title: 'Changelog', description: 'Notable changes to the Rigger marketplace, newest first.' },
		rewriteLinks(body, 'CHANGELOG.md'),
	]);
}

if (kindOf(LOGO) !== 'blob') errors.push(`${LOGO}: missing`);

if (errors.length) {
	for (const error of errors) console.error(`sync-docs: ${error}`);
	process.exit(1);
}

// A removed plugin must not leave its old page behind.
rmSync(join(docsDir, 'plugins'), { recursive: true, force: true });
for (const [path, frontmatter, body] of pages) writePage(path, frontmatter, body);
mkdirSync(join(siteDir, 'src', 'assets'), { recursive: true });
copyFileSync(join(root, LOGO), join(siteDir, 'src', 'assets', 'rigger-logo.webp'));
console.log(`sync-docs: ${plugins.length} plugin pages and the changelog`);
