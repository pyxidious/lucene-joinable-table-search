# MergeList live demonstration

From the repository root, build with `mvn package`. Run
`demo\web-demo.cmd` on Windows or
`java -Xmx2g -jar target/homework5.jar web --open` on Linux or macOS.
Open [the local app](http://127.0.0.1:8080/) if it does not open automatically.
In **Guided Demo**, choose **Fullscreen** and use **Next scenario**, **Previous**
or **Reset demo** as needed. The three scenarios run with the bundled data.

| Time | Show | Discuss |
|---|---|---|
| 0:00–0:55 | **Synthetic correctness**. Read the three live overlap scores (3, 2, 2) and exact brute-force agreement. Select **Open this trace**, then use **Next step** or **Play**. | The engine trims and deduplicates values, visits seven posting entries, and ranks ties by table ID and column position. |
| 0:55–1:45 | **Accidental overlap**. Review the five baseball results for the unemployment years 2008–2015. Expand an **Inspect column** control to show the eight witnesses and a source preview. | Each result has 100% containment. The same numerical values appear in an unrelated subject. |
| 1:45–2:45 | **Representation mismatch**. Compare the two city formats side by side. Find the **City** column in **List of museum ships**. | The full extract ranking contains zero matches for that column with state abbreviations. City names alone give overlap five and rank two. |

Switch to **Search** for audience queries. Choose a corpus, enter one value per
line or paste a JSON array, set top k, and run the search. Use **Timing breakdown**
to see the retrieval, server, and browser measurements. **Experiments** presents
saved benchmark and annotation results with their study scopes.

Exit fullscreen with Esc and stop the server with Ctrl+C. The original CLI
demo remains available through `demo/demo.sh` and `demo\demo.cmd`.
