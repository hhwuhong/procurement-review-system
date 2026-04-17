from difflib import SequenceMatcher


def compare_reviews(review_a, review_b):
    """简单比对两次评审问题，返回延续/解决/新增关系。"""

    result = {
        "resolved": [],
        "persisted": [],
        "new": [],
    }

    matched_b_ids = set()
    for issue_a in review_a.issues:
        best_match = None
        best_score = 0
        for issue_b in review_b.issues:
            if issue_b.id in matched_b_ids:
                continue
            if issue_a.dimension != issue_b.dimension:
                continue
            ratio = SequenceMatcher(None, issue_a.problem or "", issue_b.problem or "").ratio()
            if issue_a.section == issue_b.section:
                ratio += 0.1
            if ratio > best_score:
                best_score = ratio
                best_match = issue_b
        if best_match and best_score >= 0.65:
            matched_b_ids.add(best_match.id)
            best_match.comparison_status = "仍存在"
            result["persisted"].append((issue_a, best_match))
        else:
            result["resolved"].append(issue_a)

    for issue_b in review_b.issues:
        if issue_b.id not in matched_b_ids:
            issue_b.comparison_status = "新增问题"
            result["new"].append(issue_b)

    return result
