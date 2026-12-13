RUWAC v0.6.24

- Screenshots attach to nested Kimi Code drafts even when closing the Controls menu produces a hover event. Deliberate terminal input and focus changes still cancel a pending attachment.
- This fixes the intermittent broken-pipe warning seen in v0.6.23. The attachment is added to the selected draft without submitting the prompt.
