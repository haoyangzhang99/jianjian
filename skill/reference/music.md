# Music and sound effects

jianjian adds no music. HyperFrames can mix extra `<audio class="clip">` tracks (`data-start`,
`data-volume`); `npx hyperframes audio` measures where a sound peaks, so a click can land on a beat.
If the user wants background music, they choose the track; you can suggest sources whose license
allows use in videos on social platforms without credit (Pixabay Music, Mixkit) and say what to
check: the license on the track's own page, tracks registered with Content ID (claims can be
disputed with the download record), and length (most stock tracks are about 2 min: plan a loop at
a phrase boundary). Ask before downloading anything. Keep music well under the voice and fade it
with the last line. For sound effects, simple clicks and whooshes can be synthesized with ffmpeg,
which avoids licensing.
