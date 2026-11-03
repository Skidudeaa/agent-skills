Owner: start a FRESH agent session with the round folder as its working directory, then paste everything below the line. Do not tell it what the images are for beyond this text, and do not let the session that generated the round (or has seen the key) do the review.

---

This is a visual perception test. The current directory holds 20 PNG images with meaningless names. Look at every image with your eyes (open each one with your image viewer) and answer from what you see.

Hard rules:
- Eyes only. Do not measure anything. No pixel sampling, no scripts, no code, no image libraries, no color pickers, no reading of file sizes, names or metadata for hints.
- The only shell command you may run is a plain directory listing. Do not open any file except the images.
- Judge each image on its own, once. If you catch yourself computing a number, stop and answer by eye.

There are two kinds of image.

1. Swatch: two colored rectangles side by side on a near-black background. Answer `same` if the two rectangles are the same color, `different` if they are not. If unsure, still pick one and say `unsure`.
2. Page: a screenshot of a dark web UI. Either list every visible design flaw you would flag in a review (say what looks wrong and where), or answer `clean` if you would sign it off as it is. Some pages are fine.

Answer with one table, one row per image, in this form:

| file | swatch or page | answer (`same` / `different` / `clean` / flaw list) | confidence (low / medium / high) |

Put your model name and id on the first line, then the table. No other commentary.
