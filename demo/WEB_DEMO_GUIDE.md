# Live demonstration

## Start the application

From the repository root, build with `mvn package` or `mvn -o package` if
the Maven dependencies are cached. Run `demo\web-demo.cmd` on Windows, or
`java -Xmx2g -jar target/homework5.jar web --open` on macOS or Linux.
Keep the terminal open while presenting. The default local address is
<http://127.0.0.1:8080/>.

Use the language selector in the header to switch between English and Italian
during the demonstration. The current query, ranking and trace position are
preserved when you switch.

Synthetic and Mentor Extract use bundled files. Full Mentor opens a verified
prebuilt index at `indices/mentor-full` by default. To use an index already
stored elsewhere, pass its path after the port. The dataset section reports
the actual table and indexable-column counts when the index opens. For the
full index used in the experiments these are 550,271 and 2,355,380.

## Search

1. Select the dataset. A preset selects its corresponding dataset and top-k
   for you. You can then edit the values or parameters.
2. Enter one value per line, or choose a predefined query. Expand **Advanced
   options** to use a JSON array, for example to submit a literal value that
   contains a line break.
3. Set **Top-k** and optionally enable **Compare with brute force** on
   Synthetic or Mentor Extract. Select **Search**.
4. Read the posting entries visited, distinct candidates and retrieval time.
   Select a column header in the ranking to reveal its table identifier,
   shared values and available source rows. Expand **Timing breakdown** to
   see server and browser measurements. Containment is exact overlap divided
   by the number of distinct normalized query terms.

## Algorithm Explorer

Select **Explore this execution** under the results. The Explorer replays the
Java trace returned by that search. Use **Previous**, **Next**, **Play** and
**Reset**, or select a phase directly.

1. **Query preprocessing** shows the submitted values and distinct index terms.
2. **Inverted index lookup** shows the posting entries visited for each term
   across the Lucene segments.
3. **HashMap overlap accumulation** shows the recorded before and after counts
   for each captured posting-list lookup. Use **Next** or the lookup selector
   to move through the entries.
4. **Candidate sorting and tie-breaking** shows the captured ranking produced
   by Java. Equal overlaps are ordered by table identifier, then column position.
5. **Final top-k results** shows the actual returned ranks.

The trace preview captures up to 48 lookups, 8 updates per lookup and 24
sorted candidates. For larger traces the Explorer states the preview limits
reached and retains the exact totals. Source rows can be inspected for
Synthetic and Mentor Extract. Full Mentor supplies indexed column metadata
and shared values.

## Example queries for a live session

| Preset | What to show |
| --- | --- |
| Synthetic correctness | Enable brute force to see exact agreement. The Explorer shows seven posting entries visited, including the zero-posting lookup for Vienna. |
| Unemployment years | Inspect the top-ranked baseball columns. Identical years yield high containment even when the subjects differ. |
| Cities with state abbreviations, then Equivalent city names | Compare both rankings on Mentor Extract. For the second query, inspect the museum's City column to see the five shared city names. |
| Mentor cities or Frequent Mentor values | With the full index open, show the corpus counts and inspect a bounded trace alongside its full totals. |

Use the header’s **Fullscreen** button if supported by the browser. The
[terminal demonstration](../README.md#terminal-demo) remains available.
