from managed_deepagents import define_schedule

schedule = define_schedule(
    cron="0 9 * * 1",            # about 15 min from now; real life: "0 9 * * 1"
    timezone="America/Toronto",
    prompt=(
        "Make this week's stats card. Call get_weekly_metrics, pick the two most "
        "interesting numbers, and make a social-card named weekly-stats. Show the "
        "change from last week."
    ),
)