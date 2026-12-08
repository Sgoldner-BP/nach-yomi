# nach-yomi

The Nach Yomi app at https://nach.adaptbeyondpain.com. Lessons come from
https://2mishnasaday.com/nach-index/, with the text of each lesson from Sefaria.

## Updating the lesson list

On GitHub, open **Actions**, pick **Update Nach Yomi lessons**, and press
**Run workflow**. That's all. It reads the site at the pace the site asks for,
so a run takes about an hour, and it updates the app when it finishes.

- **Green check:** the list is saved and the app has it.
- **Red X:** the app's lesson list wasn't changed; the app keeps its current
  list. The reason is usually at the bottom of the run's page. Most often the
  site or Sefaria was briefly down, and running it again later fixes it.

The site adds new lessons as they're recorded. The app only gets them when this
runs, so run it again whenever you want the newest lessons.

`scrape_report.txt` lists anything on the site that needed fixing or looks
wrong, such as dead links or a missing lesson. Each run also re-reads a batch
of older lesson pages, so corrections made on the site are picked up over time.
