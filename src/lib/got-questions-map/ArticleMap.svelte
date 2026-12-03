<script lang="ts">
	import { onMount } from 'svelte';
	import {
		forceCollide,
		forceLink,
		forceManyBody,
		forceSimulation,
		forceX,
		forceY,
		type Simulation,
		type SimulationNodeDatum
	} from 'd3-force';
	import { select, type Selection } from 'd3-selection';
	import {
		zoom,
		zoomIdentity,
		type D3ZoomEvent,
		type ZoomBehavior,
		type ZoomTransform
	} from 'd3-zoom';
	import type { ArticleGraph } from './article-graph';

	type MapNode = SimulationNodeDatum & { id: number; size: number; x: number; y: number };
	type MapLink = { source: MapNode; target: MapNode };

	let {
		graph,
		selected,
		highlighted,
		expanded,
		onpick
	}: {
		graph: ArticleGraph | null;
		selected: number | null;
		highlighted: number | null;
		expanded: ReadonlySet<number>;
		onpick: (id: number) => void;
	} = $props();

	const PAPER = 'rgba(250, 250, 250, 0.82)';
	const FAINT_LINE = 'rgba(0, 0, 0, 0.2)';
	const BLACK = '#000000';
	const WHITE = '#fafafa';
	const UNSCANNED = '#a2a2a2';
	const LABEL_FONT = '500 11.5px "Archivo Variable", "Noto Sans Ethiopic", sans-serif';

	let canvas: HTMLCanvasElement;
	let ctx: CanvasRenderingContext2D | null = null;
	let width = 0;
	let height = 0;
	let camera: ZoomTransform = zoomIdentity;
	let hovered = $state<number | null>(null);
	let dragging = $state<MapNode | null>(null);
	let dragMoved = false;
	let frame = 0;
	let easeFrame = 0;
	let reducedMotion = false;
	let following: MapNode | null = null;
	let easing = false;

	// The canvas redraws on its own schedule, so these collections don't need to be reactive.
	const nodes = new Map<number, MapNode>();
	let links: MapLink[] = [];
	let simulation: Simulation<MapNode, undefined> | null = null;
	let zoomBehavior: ZoomBehavior<HTMLCanvasElement, unknown> | null = null;
	let canvasSelection: Selection<HTMLCanvasElement, unknown, null, undefined> | null = null;

	const sizeFor = (id: number) => 3.5 + Math.min(5, Math.sqrt(graph?.degree(id) ?? 0) * 0.45);

	/** Puts articles on the map, starting from the article they connect to. */
	export function add(from: number, ids: number[]) {
		if (!graph || !simulation) return;
		const origin = nodes.get(from);
		for (const id of [from, ...ids]) {
			if (nodes.has(id)) continue;
			const angle = Math.random() * Math.PI * 2;
			nodes.set(id, {
				id,
				size: sizeFor(id),
				x: (origin?.x ?? 0) + Math.cos(angle) * 30,
				y: (origin?.y ?? 0) + Math.sin(angle) * 30
			});
		}
		rebuildLinks();
		settle(0.7);
	}

	export function clear() {
		nodes.clear();
		links = [];
		simulation?.nodes([]);
		schedule();
	}

	/** Moves the camera to the article without changing the zoom level. */
	export function focus(id: number) {
		const node = nodes.get(id);
		if (!node) return;
		following = node;
		moveCamera(cameraOn(node));
	}

	function cameraOn(node: MapNode) {
		const k = camera.k;
		const x = width / 2 - node.x * k;
		const y = height / 2 - node.y * k;
		return zoomIdentity.translate(x, y).scale(k);
	}

	/** Keeps the selected article in place while the layout around it settles. */
	function followSelected() {
		if (!following || easing || !zoomBehavior || !canvasSelection) return;
		const target = cameraOn(following);
		const next = zoomIdentity
			.translate(camera.x + (target.x - camera.x) * 0.12, camera.y + (target.y - camera.y) * 0.12)
			.scale(camera.k);
		canvasSelection.call(zoomBehavior.transform, next);
	}

	export function zoomBy(factor: number) {
		following = null;
		const k = Math.min(3, Math.max(0.12, camera.k * factor));
		const cx = (width / 2 - camera.x) / camera.k;
		const cy = (height / 2 - camera.y) / camera.k;
		moveCamera(zoomIdentity.translate(width / 2 - cx * k, height / 2 - cy * k).scale(k));
	}

	/** Zooms so that every article on the map is in view. */
	export function fit() {
		if (!nodes.size) return;
		following = null;
		const all = [...nodes.values()];
		const xs = all.map((n) => n.x);
		const ys = all.map((n) => n.y);
		const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
		const pad = 90;
		const k = Math.min(
			1.6,
			Math.max(
				0.12,
				Math.min((width - pad * 2) / (x1 - x0 || 1), (height - pad * 2) / (y1 - y0 || 1))
			)
		);
		moveCamera(
			zoomIdentity
				.translate(width / 2 - ((x0 + x1) / 2) * k, height / 2 - ((y0 + y1) / 2) * k)
				.scale(k)
		);
	}

	function rebuildLinks() {
		if (!graph || !simulation) return;
		const seen = new Set<string>();
		links = [];
		for (const node of nodes.values()) {
			for (const target of graph.linksTo[node.id]) {
				const other = nodes.get(target);
				if (!other) continue;
				const key = node.id < target ? `${node.id}:${target}` : `${target}:${node.id}`;
				if (seen.has(key)) continue;
				seen.add(key);
				links.push({ source: node, target: other });
			}
		}
		simulation.nodes([...nodes.values()]);
		// Default strength weakens links at busy articles, which untangles clusters.
		simulation.force('link', forceLink<MapNode, MapLink>(links).distance(170));
	}

	function settle(alpha: number) {
		if (!simulation) return;
		if (reducedMotion) {
			simulation.stop();
			simulation.alpha(alpha);
			simulation.tick(160);
			schedule();
		} else {
			simulation.alpha(alpha).restart();
		}
	}

	function moveCamera(target: ZoomTransform) {
		if (!zoomBehavior || !canvasSelection) return;
		cancelAnimationFrame(easeFrame);
		if (reducedMotion) {
			canvasSelection.call(zoomBehavior.transform, target);
			return;
		}
		const start = camera;
		const began = performance.now();
		easing = true;
		const step = (now: number) => {
			const t = Math.min(1, (now - began) / 420);
			const e = 1 - (1 - t) ** 3;
			const next = zoomIdentity
				.translate(start.x + (target.x - start.x) * e, start.y + (target.y - start.y) * e)
				.scale(start.k + (target.k - start.k) * e);
			canvasSelection?.call(zoomBehavior!.transform, next);
			if (t < 1) easeFrame = requestAnimationFrame(step);
			else easing = false;
		};
		easeFrame = requestAnimationFrame(step);
	}

	function nodeAt(clientX: number, clientY: number) {
		const box = canvas.getBoundingClientRect();
		const x = (clientX - box.left - camera.x) / camera.k;
		const y = (clientY - box.top - camera.y) / camera.k;
		let best: MapNode | null = null;
		let bestDistance = Infinity;
		for (const node of nodes.values()) {
			const reach = (node.size + 7 / camera.k) * 1;
			const d = Math.max(Math.abs(node.x - x), Math.abs(node.y - y));
			if (d <= reach && d < bestDistance) {
				best = node;
				bestDistance = d;
			}
		}
		return best;
	}

	function schedule() {
		if (frame) return;
		frame = requestAnimationFrame(() => {
			frame = 0;
			draw();
		});
	}

	function draw() {
		if (!ctx || !graph) return;
		const { x: tx, y: ty, k } = camera;
		const sx = (n: MapNode) => n.x * k + tx;
		const sy = (n: MapNode) => n.y * k + ty;
		const focusId = hovered ?? highlighted ?? selected;

		ctx.clearRect(0, 0, width, height);

		const line = (a: MapNode, b: MapNode) => {
			ctx!.moveTo(sx(a), sy(a));
			ctx!.lineTo(sx(b), sy(b));
		};

		ctx.beginPath();
		const active: MapLink[] = [];
		for (const link of links) {
			if (link.source.id === focusId || link.target.id === focusId) active.push(link);
			else line(link.source, link.target);
		}
		ctx.strokeStyle = FAINT_LINE;
		ctx.lineWidth = 1;
		ctx.stroke();

		ctx.beginPath();
		for (const link of active) line(link.source, link.target);
		ctx.strokeStyle = BLACK;
		ctx.lineWidth = 1.25;
		ctx.stroke();

		const connected = new Set<number>();
		for (const link of active) {
			connected.add(link.source.id);
			connected.add(link.target.id);
		}

		for (const node of nodes.values()) {
			const size = Math.max(3, node.size * Math.min(1, k + 0.25));
			const x = sx(node);
			const y = sy(node);
			if (node.id === selected) {
				ctx.fillStyle = BLACK;
				ctx.fillRect(x - size - 4, y - size - 4, (size + 4) * 2, (size + 4) * 2);
				ctx.fillStyle = WHITE;
				ctx.fillRect(x - size - 2, y - size - 2, (size + 2) * 2, (size + 2) * 2);
				ctx.fillStyle = BLACK;
				ctx.fillRect(x - size, y - size, size * 2, size * 2);
			} else if (expanded.has(node.id)) {
				ctx.fillStyle = BLACK;
				ctx.fillRect(x - size, y - size, size * 2, size * 2);
			} else {
				ctx.fillStyle = graph.scanned(node.id) ? WHITE : UNSCANNED;
				ctx.strokeStyle = BLACK;
				ctx.lineWidth = node.id === focusId ? 3 : 1.5;
				ctx.fillRect(x - size, y - size, size * 2, size * 2);
				ctx.strokeRect(x - size, y - size, size * 2, size * 2);
			}
		}

		// Most important labels claim their space first, and the rest give way.
		const rank = (id: number) =>
			id === hovered
				? 0
				: id === selected
					? 1
					: id === highlighted
						? 2
						: connected.has(id)
							? 3
							: expanded.has(id)
								? 4
								: 5;
		const ordered = [...nodes.values()]
			.filter((n) => rank(n.id) < 5 || k > 0.8)
			.sort((a, b) => rank(a.id) - rank(b.id) || b.size - a.size);
		const placed: [number, number, number, number][] = [];
		ctx.font = LABEL_FONT;
		ctx.textBaseline = 'middle';
		for (const node of ordered) {
			const text = graph.label(node.id);
			const textWidth = ctx.measureText(text).width;
			const box: [number, number, number, number] = [
				sx(node) + node.size + 8,
				sy(node) - 10,
				textWidth + 10,
				20
			];
			if (box[0] > width || box[0] + box[2] < 0 || box[1] > height || box[1] + box[3] < 0) continue;
			const clashes = placed.some(
				(p) =>
					box[0] < p[0] + p[2] &&
					box[0] + box[2] > p[0] &&
					box[1] < p[1] + p[3] &&
					box[1] + box[3] > p[1]
			);
			const lead = node.id === hovered || node.id === selected || node.id === highlighted;
			if (clashes && !lead) continue;
			placed.push(box);
			ctx.fillStyle = lead ? BLACK : PAPER;
			ctx.fillRect(box[0], box[1], box[2], box[3]);
			ctx.fillStyle = lead ? WHITE : BLACK;
			ctx.fillText(text, box[0] + 5, box[1] + 10.5);
		}
	}

	function resize() {
		const box = canvas.getBoundingClientRect();
		const ratio = window.devicePixelRatio || 1;
		width = box.width;
		height = box.height;
		canvas.width = Math.round(width * ratio);
		canvas.height = Math.round(height * ratio);
		ctx?.setTransform(ratio, 0, 0, ratio, 0, 0);
		schedule();
	}

	function onPointerDown(event: PointerEvent) {
		const node = nodeAt(event.clientX, event.clientY);
		if (!node) return;
		dragging = node;
		dragMoved = false;
		canvas.setPointerCapture(event.pointerId);
	}

	function onPointerMove(event: PointerEvent) {
		if (dragging) {
			const box = canvas.getBoundingClientRect();
			const x = (event.clientX - box.left - camera.x) / camera.k;
			const y = (event.clientY - box.top - camera.y) / camera.k;
			if (Math.abs(x - dragging.x) + Math.abs(y - dragging.y) > 2) dragMoved = true;
			dragging.fx = x;
			dragging.fy = y;
			if (dragMoved) simulation?.alphaTarget(0.2).restart();
			return;
		}
		const node = nodeAt(event.clientX, event.clientY);
		if ((node?.id ?? null) !== hovered) {
			hovered = node?.id ?? null;
			schedule();
		}
	}

	function onPointerUp() {
		if (!dragging) return;
		dragging.fx = null;
		dragging.fy = null;
		dragging = null;
		simulation?.alphaTarget(0);
	}

	function onClick(event: MouseEvent) {
		if (dragMoved) {
			dragMoved = false;
			return;
		}
		const node = nodeAt(event.clientX, event.clientY);
		if (node) onpick(node.id);
	}

	$effect(() => {
		void selected;
		void highlighted;
		void expanded.size;
		schedule();
	});

	onMount(() => {
		reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
		ctx = canvas.getContext('2d');
		resize();
		const observer = new ResizeObserver(resize);
		observer.observe(canvas);

		simulation = forceSimulation<MapNode>([])
			.force('charge', forceManyBody<MapNode>().strength(-900).distanceMax(1200))
			.force('collide', forceCollide<MapNode>((n) => n.size + 34).iterations(2))
			.force('x', forceX<MapNode>(0).strength(0.035))
			.force('y', forceY<MapNode>(0).strength(0.035))
			.alphaDecay(0.035)
			.on('tick', () => {
				followSelected();
				schedule();
			})
			.stop();

		zoomBehavior = zoom<HTMLCanvasElement, unknown>()
			.scaleExtent([0.12, 3])
			.filter((event: MouseEvent & WheelEvent) => {
				if (event.type === 'wheel') return true;
				if (event.button) return false;
				return !nodeAt(event.clientX, event.clientY);
			})
			.on('start', (event: D3ZoomEvent<HTMLCanvasElement, unknown>) => {
				if (event.sourceEvent) {
					cancelAnimationFrame(easeFrame);
					easing = false;
					following = null;
				}
			})
			.on('zoom', (event: D3ZoomEvent<HTMLCanvasElement, unknown>) => {
				camera = event.transform;
				schedule();
			});
		canvasSelection = select(canvas);
		canvasSelection.call(zoomBehavior);
		canvasSelection.on('dblclick.zoom', null);

		document.fonts?.ready.then(schedule);

		return () => {
			observer.disconnect();
			simulation?.stop();
			cancelAnimationFrame(frame);
			cancelAnimationFrame(easeFrame);
		};
	});
</script>

<canvas
	bind:this={canvas}
	class:pointing={hovered !== null}
	class:dragging={dragging !== null}
	aria-label="Map of connected articles. Use the search box and the connection lists to move around it with a keyboard."
	onpointerdown={onPointerDown}
	onpointermove={onPointerMove}
	onpointerup={onPointerUp}
	onpointercancel={onPointerUp}
	onpointerleave={() => {
		if (hovered !== null) {
			hovered = null;
			schedule();
		}
	}}
	onclick={onClick}
></canvas>

<style>
	canvas {
		display: block;
		width: 100%;
		height: 100%;
		cursor: grab;
		touch-action: none;
	}
	canvas:active {
		cursor: grabbing;
	}
	canvas.pointing {
		cursor: pointer;
	}
	canvas.dragging {
		cursor: grabbing;
	}
</style>
