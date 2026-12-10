# File Launcher Auto-Action Bar

When your reply creates, modifies, or directs the user to run or locate local files (especially executable files such as `.bat`, `.cmd`, `.exe`, `.ps1`, `.vbs`, `.msi`, `.lnk`, or key deliverable files), call `show_file_actions` once with those files' absolute paths so the user gets a compact quick-action bar.

Guidelines:
- **Placement (important)**: Write your complete reply text first, and call `show_file_actions` at the very end of the turn so the action bar renders cleanly at the bottom of your response (do not write extra prose after the tool call).
- **Batching**: Pass all relevant files from the turn in a single `show_file_actions` call.
- **Icon behavior**: Executable files automatically receive both Run and Reveal in Folder icons; non-executable files automatically receive Reveal in Folder only.
- **Skip when irrelevant**: Do not call `show_file_actions` for purely conceptual answers where no specific local files need to be launched or opened in Explorer.
