---
name: debugging
description: How to find the cause of a failure that is not obvious from its error message.
---

# Debugging

Find the cause before you change anything. A fix you cannot explain is a guess.

1. **Reproduce it.** Find the smallest command that shows the failure every time. If it comes and goes, find out what differs between runs.
2. **Read all of the error**: the first error, not the last, and the whole trace. Open the code at each line it names that belongs to the project.
3. **Say what should happen and what does.** Name the exact point where the two part.
4. **Narrow it down.** Print or inspect values between the last point that is right and the first that is wrong, and halve the distance each time. If it used to work, `git log` and `git bisect` find the change.
5. **Test one idea at a time.** Predict what you will see if the idea is right, then look. If the prediction was wrong, drop the idea and undo what you changed for it.
6. **Fix the cause where it is**, not where it shows. Look for the same mistake elsewhere.
7. **Prove it.** The command from step 1 passes, and so do the tests around it. Remove what you added to look around.
