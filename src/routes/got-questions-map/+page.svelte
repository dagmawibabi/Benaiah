<script lang="ts">
	import '@fontsource-variable/archivo';
	import '@fontsource/big-shoulders-display/700';
	import '@fontsource/noto-sans-ethiopic/400';
	import '@fontsource/noto-sans-ethiopic/600';
	import { untrack } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import blackLogo from '$lib/assets/logo/BlackLogo.png';
	import { useI18n } from '$lib/i18n';
	import ArticleMap from '$lib/got-questions-map/ArticleMap.svelte';
	import { ArticleGraph, type RawGraph } from '$lib/got-questions-map/article-graph';
	import Nav from '../../components/nav/nav.svelte';
	import Seo from '../../components/seo.svelte';
	import BlurredBackground from '../../components/blurred_background.svelte';

	const DATA_PATH = '/got-questions-map-data';
	const ENGLISH = 'en';
	const AMHARIC = 'amharic';
	const ENGLISH_START = 'what-is-the-Trinity';
	const BATCH = 40;
	const LIST_PREVIEW = 60;

	const strings = {
		en: {
			title: 'Got Questions map',
			description:
				'A map of how the articles on GotQuestions.org connect. Select an article to open its connections.',
			hint: 'Select a square to open its connections.',
			find: 'Find an article',
			noMatch: 'No article matches that. Try a shorter word.',
			read: 'Read on GotQuestions.org',
			addMore: (n: string) => `Add ${n} more to the map`,
			startOver: 'Start over from this article',
			unscanned:
				"This article hasn't been scanned yet, so only the articles linking to it are listed.",
			linksTo: 'Links to',
			linkedFrom: 'Linked from',
			none: 'None yet.',
			showAll: (n: string) => `Show all ${n}`,
			zoomIn: 'Zoom in',
			zoomOut: 'Zoom out',
			fit: 'Fit map',
			onMap: (a: string, b: string) => `${a} of ${b} on map`,
			loading: 'Loading the map',
			loadError: "The map data couldn't load. Reload the page to try again.",
			totals: (a: string, l: string) => `${a} articles and ${l} links.`,
			partial: (n: string) =>
				`${n} articles scanned so far, so more connections are still to come.`,
			inherited: 'Translated articles also connect wherever their English originals do.',
			credit: 'All articles are written by',
			independent: "This is an independent map and isn't affiliated with them."
		},
		am: {
			title: 'የGot Questions ካርታ',
			description: 'የGotQuestions.org ጽሑፎች እንዴት እንደሚገናኙ የሚያሳይ ካርታ። ግንኙነቶቹን ለማየት አንድ ጽሑፍ ይምረጡ።',
			hint: 'ግንኙነቶቹን ለማየት አንድ ካሬ ይምረጡ።',
			find: 'ጽሑፍ ይፈልጉ',
			noMatch: 'የሚዛመድ ጽሑፍ የለም። አጠር ያለ ቃል ይሞክሩ።',
			read: 'በGotQuestions.org ላይ ያንብቡ',
			addMore: (n: string) => `ተጨማሪ ${n} ወደ ካርታው ያክሉ`,
			startOver: 'ከዚህ ጽሑፍ እንደገና ይጀምሩ',
			unscanned: 'ይህ ጽሑፍ ገና አልተቃኘም፤ ስለዚህ የሚታዩት ወደ እሱ የሚያገናኙት ጽሑፎች ብቻ ናቸው።',
			linksTo: 'የሚያገናኘው',
			linkedFrom: 'የሚያገናኙት',
			none: 'እስካሁን የለም።',
			showAll: (n: string) => `ሁሉንም ${n} አሳይ`,
			zoomIn: 'አቅርብ',
			zoomOut: 'አርቅ',
			fit: 'ካርታውን አስተካክል',
			onMap: (a: string, b: string) => `ከ${b} ውስጥ ${a} በካርታው ላይ`,
			loading: 'ካርታው እየተጫነ ነው',
			loadError: 'የካርታው መረጃ ሊጫን አልቻለም። እንደገና ለመሞከር ገጹን ያድሱ።',
			totals: (a: string, l: string) => `${a} ጽሑፎች እና ${l} ግንኙነቶች።`,
			partial: (n: string) => `እስካሁን ${n} ጽሑፎች ተቃኝተዋል፤ ተጨማሪ ግንኙነቶች ይመጣሉ።`,
			inherited: 'የተተረጎሙ ጽሑፎች የእንግሊዝኛ ዋና ጽሑፎቻቸው በሚገናኙበት ቦታ ሁሉ ይገናኛሉ።',
			credit: 'ሁሉም ጽሑፎች የተጻፉት በ',
			independent: 'ይህ ራሱን የቻለ ካርታ ሲሆን ከእነሱ ጋር ግንኙነት የለውም።'
		}
	};

	const { locale } = useI18n();
	const t = $derived(strings[$locale]);

	// The language button in the site's nav decides which articles the map shows.
	const language = $derived($locale === 'am' ? AMHARIC : ENGLISH);
	let graph = $state.raw<ArticleGraph | null>(null);
	let loadError = $state(false);
	let map = $state<ArticleMap>();
	let selected = $state<number | null>(null);
	let highlighted = $state<number | null>(null);
	const onMap = new SvelteSet<number>();
	const expanded = new SvelteSet<number>();
	const cache = new Map<string, ArticleGraph>();
	let requestId = 0;

	let query = $state('');
	let activeResult = $state(0);
	let searchOpen = $state(false);
	let showAllOut = $state(false);
	let showAllIn = $state(false);

	const results = $derived(graph ? graph.search(query) : []);
	const linksTo = $derived(graph && selected !== null ? graph.linksTo[selected] : []);
	const linkedFrom = $derived(graph && selected !== null ? graph.linkedFrom[selected] : []);
	const hiddenCount = $derived(
		graph && selected !== null ? graph.neighbors(selected).filter((id) => !onMap.has(id)).length : 0
	);

	function expand(id: number) {
		if (!graph) return;
		const next = graph
			.neighbors(id)
			.filter((n) => !onMap.has(n))
			.slice(0, BATCH);
		onMap.add(id);
		next.forEach((n) => onMap.add(n));
		expanded.add(id);
		map?.add(id, next);
	}

	/** Opens an article: selects it and lays out its connections on the map. */
	function open(id: number) {
		highlighted = null;
		selected = id;
		showAllOut = false;
		showAllIn = false;
		if (!expanded.has(id)) expand(id);
		map?.focus(id);
	}

	function resetMap() {
		onMap.clear();
		expanded.clear();
		map?.clear();
	}

	function startFrom(id: number) {
		resetMap();
		open(id);
	}

	function pickResult(id: number) {
		query = '';
		searchOpen = false;
		open(id);
	}

	function onSearchKey(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			searchOpen = false;
		} else if (event.key === 'ArrowDown' && results.length) {
			event.preventDefault();
			activeResult = (activeResult + 1) % results.length;
		} else if (event.key === 'ArrowUp' && results.length) {
			event.preventDefault();
			activeResult = (activeResult - 1 + results.length) % results.length;
		} else if (event.key === 'Enter' && results[activeResult] !== undefined) {
			pickResult(results[activeResult]);
		}
	}

	async function loadLanguage(code: string) {
		const request = ++requestId;
		loadError = false;
		try {
			let next = cache.get(code);
			if (!next) {
				const response = await fetch(`${DATA_PATH}/${code}.json`);
				if (!response.ok) throw new Error(String(response.status));
				next = new ArticleGraph((await response.json()) as RawGraph);
				cache.set(code, next);
			}
			if (request !== requestId) return;
			resetMap();
			selected = null;
			query = '';
			graph = next;
			const start =
				(code === ENGLISH ? next.idOf(ENGLISH_START) : undefined) ?? next.mostConnected();
			if (start !== undefined) open(start);
		} catch {
			if (request === requestId) loadError = true;
		}
	}

	$effect(() => {
		const code = language;
		untrack(() => loadLanguage(code));
	});

	const count = (n: number) => n.toLocaleString('en-US');
</script>

<Seo title={`${t.title} · Benaiah`} description={t.description} />

<BlurredBackground />

{#snippet connectionList(heading: string, ids: number[], showAll: boolean, reveal: () => void)}
	<section class="connections">
		<h3>{heading} <span>{count(ids.length)}</span></h3>
		{#if ids.length}
			<ul>
				{#each showAll ? ids : ids.slice(0, LIST_PREVIEW) as id (id)}
					<li>
						<button
							type="button"
							dir="auto"
							onclick={() => open(id)}
							onpointerenter={() => (highlighted = onMap.has(id) ? id : null)}
							onpointerleave={() => (highlighted = null)}
							onfocus={() => (highlighted = onMap.has(id) ? id : null)}
							onblur={() => (highlighted = null)}
						>
							<i class:filled={expanded.has(id)} class:outlined={onMap.has(id) && !expanded.has(id)}
							></i>
							{graph?.title(id)}
						</button>
					</li>
				{/each}
			</ul>
			{#if !showAll && ids.length > LIST_PREVIEW}
				<button type="button" class="more" onclick={reveal}>{t.showAll(count(ids.length))}</button>
			{/if}
		{:else}
			<p class="none">{t.none}</p>
		{/if}
	</section>
{/snippet}

<Nav solid />

<main>
	<div class="stage">
		<header>
			<a href="/" class="brand"><img src={blackLogo} alt="Benaiah" /></a>
			<h1>{t.title}</h1>
			<p>{t.hint}</p>
		</header>

		<ArticleMap bind:this={map} {graph} {selected} {highlighted} {expanded} onpick={open} />

		{#if loadError}
			<p class="load-error" role="alert">{t.loadError}</p>
		{/if}

		<div class="controls">
			<button type="button" aria-label={t.zoomIn} onclick={() => map?.zoomBy(1.35)}>+</button>
			<button type="button" aria-label={t.zoomOut} onclick={() => map?.zoomBy(1 / 1.35)}>−</button>
			<button type="button" class="wide" onclick={() => map?.fit()}>{t.fit}</button>
			<span>{t.onMap(count(onMap.size), count(graph?.meta.articles ?? 0))}</span>
		</div>
	</div>

	<aside>
		<div class="search">
			<label for="search">{t.find}</label>
			<input
				id="search"
				type="search"
				autocomplete="off"
				placeholder={t.find}
				role="combobox"
				aria-expanded={searchOpen && results.length > 0}
				aria-controls="search-results"
				aria-activedescendant={searchOpen && results.length ? `result-${activeResult}` : undefined}
				bind:value={query}
				oninput={() => {
					searchOpen = true;
					activeResult = 0;
				}}
				onfocus={() => (searchOpen = true)}
				onblur={() => (searchOpen = false)}
				onkeydown={onSearchKey}
			/>
			{#if searchOpen && query.trim().length >= 2}
				<ul id="search-results" role="listbox">
					{#each results as id, i (id)}
						<li id="result-{i}" role="option" aria-selected={i === activeResult}>
							<button
								type="button"
								tabindex="-1"
								dir="auto"
								class:active={i === activeResult}
								onpointerdown={(e) => e.preventDefault()}
								onclick={() => pickResult(id)}
							>
								{graph?.title(id)}
							</button>
						</li>
					{:else}
						<li class="none">{t.noMatch}</li>
					{/each}
				</ul>
			{/if}
		</div>

		{#if graph && selected !== null}
			<article>
				{#if graph.topic(selected)}<p class="topic" dir="auto">{graph.topic(selected)}</p>{/if}
				<h2 dir="auto">{graph.title(selected)}</h2>
				<a class="read" href={graph.url(selected)} target="_blank" rel="noopener">{t.read}</a>
				<div class="actions">
					{#if hiddenCount > 0}
						<button type="button" onclick={() => selected !== null && expand(selected)}>
							{t.addMore(count(Math.min(hiddenCount, BATCH)))}
						</button>
					{/if}
					<button type="button" onclick={() => selected !== null && startFrom(selected)}>
						{t.startOver}
					</button>
				</div>

				{#if !graph.scanned(selected)}
					<p class="unscanned">{t.unscanned}</p>
				{/if}

				{@render connectionList(t.linksTo, linksTo, showAllOut, () => (showAllOut = true))}
				{@render connectionList(t.linkedFrom, linkedFrom, showAllIn, () => (showAllIn = true))}
			</article>
		{:else if !loadError}
			<p class="loading">{t.loading}</p>
		{/if}

		<div class="credit">
			{#if graph}
				<p>
					{t.totals(count(graph.meta.articles), count(graph.meta.links))}
					{#if graph.meta.scanned > 0 && graph.meta.scanned < graph.meta.articles}
						{t.partial(count(graph.meta.scanned))}
					{/if}
				</p>
				{#if language !== ENGLISH}<p>{t.inherited}</p>{/if}
			{/if}
			<p>
				{t.credit}
				<a href="https://www.gotquestions.org" target="_blank" rel="noopener"
					>Got Questions Ministries</a
				>. {t.independent}
			</p>
		</div>
	</aside>
</main>

<style>
	main {
		--black: #000000;
		--iron: #4a4a4a;
		--surface: #e4e4e4;
		--white: #fafafa;
		--display: 'Big Shoulders Display', 'Noto Sans Ethiopic', 'Arial Narrow', sans-serif;
		--text: 'Archivo Variable', 'Noto Sans Ethiopic', Arial, sans-serif;
		display: grid;
		grid-template-columns: minmax(0, 1fr) 21rem;
		height: calc(100svh - 3.5rem);
		color: var(--black);
		font-family: var(--text);
	}

	.stage {
		position: relative;
		min-width: 0;
		overflow: hidden;
	}

	header {
		position: absolute;
		z-index: 1;
		top: 1rem;
		left: 1rem;
		padding: 0.25rem 0.375rem;
		background: rgb(250 250 250 / 0.8);
		pointer-events: none;
	}
	.brand {
		display: none;
		margin-bottom: 0.375rem;
		pointer-events: auto;
	}
	.brand img {
		width: 5.5rem;
	}
	h1 {
		font-size: 0.875rem;
		font-weight: 600;
		line-height: 1.3;
	}
	header p {
		font-size: 0.8125rem;
		line-height: 1.3;
	}

	.controls {
		position: absolute;
		z-index: 1;
		left: 1rem;
		bottom: 1rem;
		display: flex;
		align-items: stretch;
		gap: 1px;
	}
	.controls button {
		width: 2rem;
		height: 2rem;
		background: var(--black);
		color: var(--white);
		font-size: 1rem;
	}
	.controls button.wide {
		width: auto;
		padding-inline: 0.625rem;
		font-size: 0.75rem;
		font-weight: 600;
	}
	.controls button:hover {
		background: var(--iron);
	}
	.controls span {
		display: flex;
		align-items: center;
		padding-inline: 0.625rem;
		background: rgb(250 250 250 / 0.8);
		font-size: 0.75rem;
		font-variant-numeric: tabular-nums;
		white-space: nowrap;
	}

	.load-error {
		position: absolute;
		left: 1rem;
		bottom: 4rem;
		max-width: 26rem;
		padding: 0.5rem 0.75rem;
		background: var(--black);
		color: var(--white);
		font-size: 0.8125rem;
	}

	aside {
		display: flex;
		flex-direction: column;
		min-height: 0;
		overflow-y: auto;
		background: var(--white);
		border-left: 1px solid var(--black);
	}

	.search {
		position: sticky;
		z-index: 2;
		top: 0;
		padding: 0.625rem 1rem;
		background: var(--black);
		color: var(--white);
	}
	.search label {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
		white-space: nowrap;
	}
	.search input {
		width: 100%;
		height: 2rem;
		padding-inline: 0.5rem;
		border: 0;
		border-radius: 0;
		background: var(--white);
		color: var(--black);
		font-size: 0.8125rem;
	}
	.search input::placeholder {
		color: var(--iron);
	}
	.search input:focus-visible {
		outline: 2px solid var(--white);
		outline-offset: 2px;
	}
	.search ul {
		position: absolute;
		top: 100%;
		left: 0;
		right: 0;
		max-height: 60svh;
		overflow-y: auto;
		background: var(--black);
		border-top: 1px solid var(--iron);
		border-bottom: 0.625rem solid var(--black);
		font-size: 0.8125rem;
	}
	.search li button {
		width: 100%;
		padding: 0.5rem 1rem;
		line-height: 1.3;
		text-align: start;
	}
	.search li button:hover,
	.search li button.active {
		background: var(--white);
		color: var(--black);
	}
	.search li.none {
		padding: 0.5rem 1rem;
	}

	article {
		flex: 1;
		padding: 1rem;
	}
	.topic {
		margin-bottom: 0.25rem;
		font-size: 0.75rem;
	}
	h2 {
		font-family: var(--display);
		font-size: 1.375rem;
		font-weight: 700;
		line-height: 1.1;
		text-wrap: balance;
	}
	.read {
		display: block;
		margin-top: 0.75rem;
		padding: 0.375rem 0.625rem;
		background: var(--black);
		color: var(--white);
		font-size: 0.8125rem;
		font-weight: 600;
		text-align: center;
	}
	.read:hover {
		background: var(--iron);
	}
	.actions {
		display: flex;
		flex-direction: column;
		gap: 1px;
		margin-top: 1px;
		background: var(--black);
	}
	.actions button {
		padding: 0.375rem 0.625rem;
		background: var(--surface);
		font-size: 0.8125rem;
		font-weight: 500;
	}
	.actions button:hover {
		background: var(--white);
	}
	.unscanned {
		margin-top: 0.75rem;
		padding: 0.5rem 0.625rem;
		background: var(--surface);
		font-size: 0.8125rem;
		line-height: 1.4;
	}

	.connections {
		margin-top: 1.25rem;
	}
	h3 {
		display: flex;
		justify-content: space-between;
		padding-bottom: 0.25rem;
		border-bottom: 1px solid var(--black);
		font-size: 0.8125rem;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
	.connections li button {
		display: grid;
		grid-template-columns: 0.5rem 1fr;
		gap: 0.5rem;
		width: 100%;
		padding: 0.375rem 0;
		border-bottom: 1px solid var(--surface);
		font-size: 0.8125rem;
		line-height: 1.3;
		text-align: start;
	}
	.connections li button:hover {
		background: var(--surface);
		box-shadow:
			-0.5rem 0 0 var(--surface),
			0.5rem 0 0 var(--surface);
	}
	.connections i {
		width: 0.5rem;
		height: 0.5rem;
		margin-top: 0.25rem;
	}
	.connections i.outlined {
		border: 1px solid var(--black);
	}
	.connections i.filled {
		background: var(--black);
	}
	.more {
		width: 100%;
		margin-top: 0.5rem;
		padding: 0.375rem;
		background: var(--surface);
		font-size: 0.8125rem;
		font-weight: 500;
	}
	.more:hover {
		background: var(--black);
		color: var(--white);
	}
	.none,
	.loading {
		padding-block: 0.5rem;
		font-size: 0.8125rem;
	}
	.loading {
		padding: 1rem;
	}

	.credit {
		padding: 0.75rem 1rem;
		border-top: 1px solid var(--surface);
		font-size: 0.6875rem;
		line-height: 1.4;
	}
	.credit p + p {
		margin-top: 0.25rem;
	}
	.credit a {
		text-decoration: underline;
		text-underline-offset: 2px;
	}

	main button:focus-visible,
	main a:focus-visible {
		outline: 2px solid var(--black);
		outline-offset: 2px;
	}
	.search button:focus-visible,
	.controls button:focus-visible {
		outline-color: var(--white);
	}

	@media (max-width: 860px) {
		main {
			display: flex;
			flex-direction: column;
			height: auto;
		}
		.stage {
			height: 72svh;
			flex: none;
		}
		aside {
			overflow: visible;
			border-left: 0;
			border-top: 1px solid var(--black);
		}
	}

	/* The site nav hides its logo on small screens, so the map shows it here. */
	@media (max-width: 767px) {
		.brand {
			display: block;
		}
	}
</style>
