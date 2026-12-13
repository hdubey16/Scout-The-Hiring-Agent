# Agent graph

Generated from the compiled graph with `get_graph().draw_mermaid()`.

## Default (plan approval off)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	intake(intake)
	clarify(clarify)
	plan_search(plan_search)
	fetch_agent(fetch_agent)
	tools(tools<hr/><small><em>__tools = search_jobs</em></small>)
	collect_postings(collect_postings)
	broaden(broaden)
	compute_stats(compute_stats)
	analyze_batch(analyze_batch)
	merge_skills(merge_skills)
	assess_outlook(assess_outlook)
	write_brief(write_brief)
	render_markdown(render_markdown)
	save_preferences(save_preferences)
	__end__([<p>__end__</p>]):::last
	__start__ --> intake;
	analyze_batch --> merge_skills;
	assess_outlook --> write_brief;
	broaden --> fetch_agent;
	clarify --> intake;
	collect_postings -.-> broaden;
	collect_postings -.-> compute_stats;
	compute_stats -.-> analyze_batch;
	compute_stats -.-> merge_skills;
	fetch_agent -. &nbsp;__end__&nbsp; .-> collect_postings;
	fetch_agent -.-> tools;
	intake -.-> clarify;
	intake -.-> plan_search;
	merge_skills --> assess_outlook;
	plan_search --> fetch_agent;
	render_markdown --> save_preferences;
	tools --> fetch_agent;
	write_brief --> render_markdown;
	save_preferences --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## With `PLAN_APPROVAL=1` / `--approve-plan`

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	intake(intake)
	clarify(clarify)
	plan_search(plan_search)
	fetch_agent(fetch_agent)
	tools(tools<hr/><small><em>__tools = search_jobs</em></small>)
	collect_postings(collect_postings)
	broaden(broaden)
	compute_stats(compute_stats)
	analyze_batch(analyze_batch)
	merge_skills(merge_skills)
	assess_outlook(assess_outlook)
	write_brief(write_brief)
	render_markdown(render_markdown)
	save_preferences(save_preferences)
	approve_plan(approve_plan)
	__end__([<p>__end__</p>]):::last
	__start__ --> intake;
	analyze_batch --> merge_skills;
	approve_plan --> fetch_agent;
	assess_outlook --> write_brief;
	broaden --> fetch_agent;
	clarify --> intake;
	collect_postings -.-> broaden;
	collect_postings -.-> compute_stats;
	compute_stats -.-> analyze_batch;
	compute_stats -.-> merge_skills;
	fetch_agent -. &nbsp;__end__&nbsp; .-> collect_postings;
	fetch_agent -.-> tools;
	intake -.-> clarify;
	intake -.-> plan_search;
	merge_skills --> assess_outlook;
	plan_search --> approve_plan;
	render_markdown --> save_preferences;
	tools --> fetch_agent;
	write_brief --> render_markdown;
	save_preferences --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
