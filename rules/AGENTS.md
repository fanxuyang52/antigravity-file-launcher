# File Launcher Auto-Action Bar

**Mandatory rule:** Whenever your reply explicitly mentions, creates, modifies, or links any local file (especially any clickable `[filename](file:///...)` link in your response), you **MUST** call `show_file_actions` once at the very end of your turn with the absolute paths of **all** local files mentioned in that reply.

Guidelines:
- **No silent skipping**: Do NOT judge whether the user "probably needs to open it" — if a local file is explicitly referenced in your reply, include it in `show_file_actions`. Only skip `show_file_actions` when your reply mentions zero specific local files.
- **Placement**: Write your complete reply text first, then call `show_file_actions` at the very end so the file card renders cleanly at the bottom of the response (do not add extra prose after the tool call).
- **Batching**: Pass all files mentioned in the current reply in a single `show_file_actions` call (deduplicated).
- **Icon behavior**: Executable files (`.bat`, `.cmd`, `.exe`, `.ps1`, `.vbs`, `.msi`, `.lnk`, `.com`) automatically get both Run and Reveal in Folder icons; all other files automatically get Reveal in Folder only.
