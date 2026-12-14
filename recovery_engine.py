
def calculate_recovery(
    interruption_minutes,
    complexity,
    recall_confidence
):
    score = 0

    # Interruption duration
    if interruption_minutes >= 30:
        score += 3
    elif interruption_minutes >= 10:
        score += 2
    else:
        score += 1

    # Task complexity
    if complexity == "high":
        score += 2
    elif complexity == "medium":
        score += 1

    # Recall confidence
    if recall_confidence == "low":
        score += 2
    elif recall_confidence == "medium":
        score += 1

    if score <= 2:
        return {
            "mode": "QUICK RESUME",
            "message": "Continue directly from where you stopped."
        }

    elif score <= 5:
        return {
            "mode": "SMART RECAP",
            "message": "Review your completed work and next action before continuing."
        }

    else:
        return {
            "mode": "FULL RECOVERY",
            "message": "Review your previous progress carefully before restarting."
        }
