# Checking an exported page

Read before calling any page done. A viewport at scale inside its frame is the base of a sheet, not a checked one: a check that only confirms scale, scene and framing is not a review.

Facts marked measured were seen on LayOut 2026.1 for Windows.

## Contents

- Export to read
- Read the whole set, then up close
- The questions
- What the paper does to text
- Reading the files themselves
- What a pixel difference can show
- What was not checked

## Export to read

- Export the pages to read at 170 dpi or more (`export` in the build, or `layout_export`): smaller text does not read below that. Medium quality is enough to check; issue at high (LayOut's help).
- PNG pages are `page_<n>_<page name>.png` with `n` padded to the page count's digits: `page_07_...` in a document of 26 pages, `page_7_...` in one of 9. A one-page export is `page.png`. Find pages by the number, never by a padded guess (measured).
- A PNG export draws a dark first row of pixels on every page; the PDF does not (measured). It is not on the sheet.
- LayOut writes the export's dpi into each PNG (measured), so `page_images.py` finds it.

## Read the whole set, then up close

1. `uv run {baseDir}/scripts/page_images.py sheet FOLDER sheet.png` and look at the whole set: a missing drawing, a black page, a page out of order, a table over a drawing.
2. `page_images.py crop PAGE.png crop.png --mm X0,Y0,X1,Y1 --dpi 170 --zoom 2` over each region where the smallest text sits, until it reads. Read every page that changed, at that size.
3. Read the PDF too when it is the delivery: count its pages with a PDF reader, not a text search (compressed files hide their page objects from a search; measured).

## The questions

Answer each one on each page, and fix and build again until each answer closes:

1. Does each dimension sit on the element it measures, and is its value the model's? `layout_build` returns every value it placed; compare each with the numbers the model gave.
2. Does each callout end on the thing it names?
3. Does any text cross the frame, the title block, a title, another text, a dimension or a drawing?
4. Does any table cut a line of its text? A two-line cell needs a row taller than twice its font, plus the padding.
5. Does each title's scale match its viewport's scale? A title proves nothing: a set of views titled 1:50 measured 1:63 (`layout_inspect` read scale 0.01585) (measured).
6. Is any dimension shorter than its own text? A 0.10 m dimension on a plan could not hold its number, and a leader note took its place (measured).
7. Did any dimension text land on a drawing? One that did exported with no number at all, until its line moved onto the floor (measured).
8. Does each symbol on the drawing have its row in the schedule, and each row its symbol?
9. Does the footer show the right file name? It prints the name of the file it is in (`edit.md`).

## What the paper does to text

Practice from the first sheets made this way, not measured:

- A dimension narrower than its text puts the number outside or over a neighbour: below about 8 mm on paper, join it with its neighbour or say it in a callout.
- Text over a dark texture needs to be white or have a white box behind it; a dimension over a black object does not read: move its line.
- Nothing goes outside the frame of the title block.

## Reading the files themselves

- `layout_inspect` with `detail` flags a dimension whose text disagrees with its measured length, and gives each viewport's scale, turn and modified flags. A viewport flagged modified was changed in LayOut (`edit.md`).
- `layout_file.py entities` gives the same without SketchUp, and `diff` against the previous delivery lists what changed.

## What a pixel difference can show

- `page_images.py diff A B` lists the regions that changed, in paper millimetres, page by page for two export folders; `--mask-mm` leaves out a region that is meant to change, such as the footer.
- It shows where to look. It cannot show a page unchanged: raster drawings render differently on every export (measured). For that, compare the files (`edit.md`).
- Pages must be exported at the same dpi and paper size, and a page inserted before others shifts the numbers: compare the right pairs.

## What was not checked

Say it with every delivery: no page was opened in the LayOut app; the check is the exported images, the PDF and the files. The user sees in LayOut what an export does not show, such as a reference LayOut asks to update.
