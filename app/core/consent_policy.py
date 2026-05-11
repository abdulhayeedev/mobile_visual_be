"""Static informed-consent copy versioned with the API (replace text per institutional review)."""

POLICY_VERSION: str = "1.0.0"
POLICY_TITLE: str = "Audio–visual research processing"
POLICY_SUMMARY: str = (
    "Short videos are analysed to extract non-identifying geometric and acoustic features. "
    "Raw video from the analyse endpoint is not kept after processing. "
    "Registering consent here records your agreement for linked sessions only."
)
POLICY_FULL_TEXT: str = (
    f"{POLICY_SUMMARY}\n\n"
    "You may withdraw participation by discontinuing use of the app. "
    "This system is not intended for surveillance, biometric authentication, or identity recognition. "
    "Contact your study coordinator for questions."
)
