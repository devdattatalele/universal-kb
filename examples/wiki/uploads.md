# Uploads

A failed upload is retried three times, with a longer wait each time: 1 s, 5 s, 30 s.

After the third failure the file is moved to a holding folder and its owner is told.
