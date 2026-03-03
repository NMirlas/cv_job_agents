from typing import List, Dict
from schemas import JobPosting
from agent_analyst import analyze_cv
from job_search import search_jobs_with_meta
from ranker import rank_jobs, dynamic_threshold, filter_top_k

MAX_RETRIES = 3

def run_smart_job_search(cv_text: str, top_k: int = 10) -> List[JobPosting]:
    """
    main workflow:
    1) agent generates strategies (strict/broad/creative)
    2) run searches and collect unique jobs
    3) rank by embeddings
    4) dynamic threshold based on strict seed results
    5) keep searching until we have enough above threshold (or retries end)
    """

    if top_k <= 10:
        top_k = 10

    unique_jobs: Dict[str, JobPosting] = {}

    # agent feedback
    all_failed_queries: List[str] = []

    attempt = 0
    threshold: float = 0.0
    threshold_ready = False

    while attempt <= MAX_RETRIES:
        attempt += 1
        is_retry = (attempt > 1)

        print(f"\nRound {attempt}/{MAX_RETRIES + 1} (Target top_k={top_k})...")

        # analyze cv and generate strategies
        if is_retry:
            print("changing strategy based on failures")
            analysis_result = analyze_cv(cv_text, failed_queries=all_failed_queries)
        else:
            print("Initial analysis")
            analysis_result = analyze_cv(cv_text)

        if not analysis_result.search_strategies:
            print("Agent has no strategies. Stopping.")
            break

        # run each strategy
        for idx, strategy in enumerate(analysis_result.search_strategies):
            print(f"searching: '{strategy.query}' ({strategy.location})")

            # fetch jobs + meta
            results, meta = search_jobs_with_meta(strategy, limit=max(10, top_k))

            raw_count = int(meta.get("raw_count", 0) or 0)
            unique_count = int(meta.get("unique_count", 0) or 0)

            # agent feedback errors,zero results
            if not results:
                fail_desc = (
                    f"Query '{strategy.query}' in '{strategy.location}' -> 0 results. "
                    f"meta={meta.get('theirstack_error') or meta.get('skipped')}"
                )
                all_failed_queries.append(fail_desc)
                print("      -> 0 results.")
                continue

            # add to job pool
            new_in_batch = 0
            for job in results:
                job.strategy_idx = idx
                job_id = job.link if job.link else job.title

                if job_id not in unique_jobs:
                    unique_jobs[job_id] = job
                    new_in_batch += 1

            print(f"      -> Found {unique_count} clean, {new_in_batch} new unique.")

            # threshold is based on strict seed only once
            if idx == 0 and not threshold_ready:
                print("Ranking strict seed to set dynamic threshold...")

                seed_ranked = rank_jobs(cv_text, results)
                th = dynamic_threshold(seed_ranked)

                # keep a possible minimum so threshold is not zero
                if th < 0.20:
                    th = 0.20

                threshold = float(th)
                threshold_ready = True

                print(f"Seed threshold set to: {threshold}")

        # in case we still didnt set a threshold
        if not threshold_ready:
            threshold = 0.20
            threshold_ready = True
            print("No seed results. Using default threshold=0.20")

        # rank current pool
        pool_list = list(unique_jobs.values())
        if not pool_list:
            print("No jobs collected yet.")
            continue

        ranked_all = rank_jobs(cv_text, pool_list)
        kept = filter_top_k(ranked_all, top_k=top_k, threshold=threshold)

        print(f"Pool size: {len(ranked_all)} | kept above threshold: {len(kept)} (threshold={threshold})")

        # if we have enough above threshold, stop
        if len(kept) >= top_k:
            print("Target reached above threshold! Exiting loop.")
            break

        # if retries are done, stop
        if attempt >= (MAX_RETRIES + 1):
            break

        # small feedback to agent if we keep getting low quality
        if len(ranked_all) >= max(15, top_k) and len(kept) == 0:
            all_failed_queries.append(
                f"Ranking: pool={len(ranked_all)} but 0 above threshold={threshold}. Try different titles/location."
            )

    # final step rank and apply threshold
    final_pool = list(unique_jobs.values())
    if not final_pool:
        print("\nDone. Returning 0 jobs.")
        return []

    final_ranked = rank_jobs(cv_text, final_pool)

    # if we dont even have top_k results return ranked as is
    if len(final_ranked) <= top_k:
        print(f"\nDone. Returning {len(final_ranked)} ranked jobs (no need to threshold).")
        return final_ranked

    final_kept = filter_top_k(final_ranked, top_k=top_k, threshold=threshold)
    print(f"\nDone. Returning {len(final_kept)} jobs above threshold={threshold}.")
    return final_kept
