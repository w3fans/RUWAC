RUWAC v0.6.28

- Copy long HTTP and HTTPS query links from terminal output without picking up display indentation. This also applies to linear selections inside nested RUWAC clients.
- The fix recognizes query parameters and percent escapes at indented row boundaries. Existing encoded spaces, ordinary multiline text and rectangular selections retain their original meaning.
- Open a new desktop window with the updated application. For nested terminal selection, reconnect using the updated client. Running shells can stay open.
