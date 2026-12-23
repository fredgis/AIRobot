"""Link one review to one episode, not to every high-scoring minute."""


def unique(rows, key):
    result = {}
    for row in rows:
        value = row[key]
        if not value:
            raise ValueError(f"Missing {key}")
        if value in result and result[value] != row:
            raise ValueError(f"Conflicting {key}: {value}")
        result[value] = row
    return result


def summarize(windows, feedback):
    by_event = unique(windows, "eventId")
    triggers = unique((w for w in by_event.values() if w["streak"] == 3), "episodeId")
    reports = unique(feedback, "incidentId")
    results = {"confirmed": 0, "falseAlarm": 0, "unreviewed": 0}
    for key in triggers:
        outcome = reports[key]["outcome"] if key in reports else "unreviewed"
        if outcome not in results:
            raise ValueError(f"Invalid outcome for {key}: {outcome}")
        results[outcome] += 1
    return results
