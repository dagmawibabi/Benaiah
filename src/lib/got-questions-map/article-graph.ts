export type RawGraph = {
	meta: { articles: number; scanned: number; links: number; built: string; base: string };
	topics: string[];
	/** slug, full title, short label, topic index (-1 if none), 1 if the page has been scanned */
	nodes: [string, string, string, number, number][];
	/** Outgoing links per node, as node indexes */
	links: number[][];
};

export class ArticleGraph {
	readonly meta: RawGraph['meta'];
	readonly linksTo: number[][];
	readonly linkedFrom: number[][];
	private readonly raw: RawGraph;
	private readonly haystack: string[];
	private readonly bySlug = new Map<string, number>();

	constructor(raw: RawGraph) {
		this.raw = raw;
		this.meta = raw.meta;
		this.linksTo = raw.links;
		this.linkedFrom = raw.nodes.map(() => []);
		raw.links.forEach((targets, source) => {
			for (const target of targets) this.linkedFrom[target].push(source);
		});
		this.haystack = raw.nodes.map(([, title, label]) => `${label} ${title}`.toLowerCase());
		raw.nodes.forEach(([slug], id) => this.bySlug.set(slug, id));
		const byReach = (a: number, b: number) => this.degree(b) - this.degree(a);
		this.linksTo.forEach((list) => list.sort(byReach));
		this.linkedFrom.forEach((list) => list.sort(byReach));
	}

	idOf(slug: string) {
		return this.bySlug.get(slug);
	}
	title(id: number) {
		return this.raw.nodes[id][1];
	}
	label(id: number) {
		return this.raw.nodes[id][2];
	}
	topic(id: number) {
		return this.raw.topics[this.raw.nodes[id][3]] ?? '';
	}
	scanned(id: number) {
		return this.raw.nodes[id][4] === 1;
	}
	url(id: number) {
		return `${this.meta.base}${this.raw.nodes[id][0]}.html`;
	}
	/** The article with the most connections, used as a starting point. */
	mostConnected() {
		let best: number | undefined;
		this.raw.nodes.forEach((_, id) => {
			if (best === undefined || this.degree(id) > this.degree(best)) best = id;
		});
		return best;
	}
	degree(id: number) {
		return this.linksTo[id].length + this.linkedFrom[id].length;
	}

	/** Every connected article once: two-way links first, then the most connected. */
	neighbors(id: number) {
		const out = new Set(this.linksTo[id]);
		const incoming = new Set(this.linkedFrom[id]);
		const score = (n: number) => (out.has(n) && incoming.has(n) ? 1_000_000 : 0) + this.degree(n);
		return [...new Set([...out, ...incoming])].sort((a, b) => score(b) - score(a));
	}

	search(query: string, limit = 8) {
		const q = query.trim().toLowerCase();
		if (q.length < 2) return [];
		const scored: [number, number][] = [];
		this.haystack.forEach((text, id) => {
			const at = text.indexOf(q);
			if (at >= 0) scored.push([id, (at === 0 ? 0 : 1000) + at - Math.min(this.degree(id), 500)]);
		});
		return scored
			.sort((a, b) => a[1] - b[1])
			.slice(0, limit)
			.map(([id]) => id);
	}
}
