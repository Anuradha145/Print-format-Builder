app_name = "print_studio"
app_title = "AI Print Studio"
app_publisher = "AI Print Studio"
app_description = "Safe, editable AI-assisted print format creation"
app_email = "support@example.invalid"
app_license = "MIT"

doctype_js = {"Print Format": "public/js/print_format.js"}

scheduler_events = {"daily": ["print_studio.cleanup.purge_expired_jobs"]}
