from managed_deepagents import define_schedule

schedule = define_schedule(
    cron="0 9 * * 1",  # every Monday 9:00am
    timezone="America/Toronto",
    prompt=(
        "Make this week's stats card. Call get_weekly_metrics, pick the two most "
        "interesting numbers, and make a social-card named weekly-stats. Show the "
        "change from last week."
    ),
    deliver_to={
        "channel": "slack",
        "to": {"type": "provider_conversation", "conversation_id": "Cxxxxxxx"},
    },
)