# InDesign Record Gap Correction

## Objective

Fix the InDesign ExtendScript (for InDesign 2023) that is creating gaps larger than the specified 0.5mm between data merge records, despite the script setting GAP_MM = 0.5.

## Problem Analysis

### Root Cause Identification

The current gap algorithm has multiple fundamental flaws:

**Flaw 1: Incorrect Record Boundary Detection**
- The script groups items by Y-position clusters using rounded coordinates
- It assumes the "largest cluster" represents the current record
- This fails when multiple records exist on the same page, or when items span different Y-positions within a single record

**Flaw 2: Per-Page Processing Instead of Per-Record**
- The loop iterates through pages: `for (var p = 0; p < doc.pages.length; p++)`
- Data merge in InDesign creates one record per page only when configured that way
- If multiple records exist on a single page, only one record boundary is calculated per page

**Flaw 3: Cumulative Position Drift**
- The algorithm tracks `lastRecordBottom` across pages
- When a record is moved down to create the gap, its new bottom position is stored
- However, subsequent layout operations (processPageLayout) may shift elements further
- This causes compounding errors across multiple records

**Flaw 4: Gap Measurement Timing**
- Gap correction runs before `processPageLayout`
- Layout operations modify item positions after gap calculation
- The final rendered gap differs from the calculated gap

**Flaw 5: Geometric Bounds Misinterpretation**
- `geometricBounds` returns [y1, x1, y2, x2] in InDesign
- The script correctly uses [0] for top and [2] for bottom
- However, moving items by modifying `geometricBounds` can trigger auto-layout behaviors
- InDesign may apply spacing rules or alignment constraints that override manual positioning

## Design Solution

### Strategy Overview

Replace the page-based clustering approach with a record-based iteration that:
1. Detects individual data merge records accurately
2. Measures actual visual boundaries including all grouped elements
3. Applies gap corrections after all layout operations complete
4. Uses transformation-based movement instead of bounds manipulation

### Core Design Principles

| Principle | Rationale |
|-----------|-----------|
| Record detection via data merge fields | InDesign tracks merge records internally; use this metadata instead of geometric clustering |
| Post-layout gap correction | Apply gap logic after all auto-fit, text-shrink, and layout operations complete |
| Move entire record groups atomically | Avoid partial movements that break visual coherence |
| Measure from visual bounding box | Include all visible elements (frames, text, images, groups) in boundary calculation |
| Single-pass correction | Calculate all offsets first, then apply movements in one operation |

### Proposed Algorithm Flow

```mermaid
flowchart TD
    A[Start: Merged Document Created] --> B[Step 1: Fit All Images]
    B --> C[Step 2: Process Page Layout for Each Page]
    C --> D[Step 3: Force Image Fit Again]
    D --> E[Step 4: Detect All Data Merge Records]
    E --> F[Step 5: Calculate Visual Bounds Per Record]
    F --> G[Step 6: Calculate Gap Corrections]
    G --> H[Step 7: Apply Movements Using Transform]
    H --> I[End: Gaps Corrected]
    
    style E fill:#ffeb3b
    style F fill:#ffeb3b
    style G fill:#ffeb3b
    style H fill:#ffeb3b
```

### Detailed Component Design

#### Component 1: Record Detection

**Purpose**: Identify distinct data merge records in the document

**Approach**:
- InDesign data merge creates page items with specific properties
- Records can be detected by examining parent page relationships
- Each record's items share a common origin from the merge template

**Detection Logic**:
| Method | Description | Reliability |
|--------|-------------|-------------|
| Page-based grouping | Assume each page = one record | High (if records span pages) |
| Y-position clustering | Group items by vertical position | Medium (fails with multi-column layouts) |
| Data merge metadata | Use InDesign's internal record tracking | High (if accessible via scripting) |

**Recommended Method**: Page-based with validation
- Treat each page as a separate record
- Validate by checking if items span expected Y-range
- Handle edge case where multiple records exist on one page

#### Component 2: Visual Boundary Calculation

**Purpose**: Determine the exact top and bottom positions of each record

**Boundary Detection Strategy**:

For each record (page):
1. Iterate through all page items (allPageItems)
2. Include: TextFrames, Rectangles, Groups, GraphicLines, Ovals
3. Exclude: Master page items, locked layers, hidden items
4. Calculate: minimum Y (top) and maximum Y (bottom) across all items
5. Account for: stroke widths, drop shadows, effects

**Bounding Box Calculation**:

For each item in record:
- Use `visibleBounds` instead of `geometricBounds` (includes effects)
- Extract top: `visibleBounds[0]`
- Extract bottom: `visibleBounds[2]`
- Track minimum top and maximum bottom across all items

#### Component 3: Gap Correction Calculation

**Purpose**: Determine how much each record needs to move

**Calculation Logic**:

```mermaid
flowchart LR
    A[Record N-1 Bottom] --> B[Measure Gap to Record N Top]
    B --> C{Gap < 0.5mm?}
    C -->|Yes| D[Calculate Offset = 0.5mm - Current Gap]
    C -->|No| E[Offset = 0]
    D --> F[Store Offset for Record N]
    E --> F
    F --> G[Add to Cumulative Offset]
```

**Offset Accumulation**:
- Record 1: No offset (reference position)
- Record 2: Offset based on gap to Record 1
- Record 3: Offset = Record 2 offset + gap correction
- This ensures downstream records shift to maintain consistency

#### Component 4: Movement Application

**Purpose**: Apply calculated offsets to reposition records

**Movement Strategy**:

Avoid directly modifying `geometricBounds` because:
- Triggers InDesign auto-layout behaviors
- May break group hierarchies
- Can cause items to resize instead of move

**Recommended Approach**: Use `move()` method

For each item in record:
- Calculate vertical offset in points
- Call `item.move([0, offset])` (move horizontally 0, vertically by offset)
- Preserve all other properties (size, rotation, formatting)

**Alternative Approach**: Transform matrix

- Apply transformation: `item.transform(CoordinateSpaces.INNER_COORDINATES, [1, 0, 0, 1, 0, offset])`
- More precise for grouped items
- Avoids side effects from bounds manipulation

### Edge Cases and Constraints

| Edge Case | Design Handling |
|-----------|----------------|
| Records with varying heights | Calculate gap independently for each record pair; don't assume uniform height |
| Grouped items spanning multiple records | Use page boundaries as definitive record separators |
| Rotated or transformed items | Use `visibleBounds` which accounts for transformations |
| Records extending beyond page margins | Include all items regardless of position; rely on InDesign's overflow handling |
| Empty records (no images) | Calculate bounds from text frames alone; apply same gap logic |
| First record on page | No gap adjustment; use as anchor position |

### Validation Approach

**Gap Verification Method**:

After applying corrections:
1. Re-measure gaps between all consecutive records
2. Log actual gap values in points and mm
3. Alert if any gap deviates from target by more than 0.1mm
4. Provide diagnostic output showing: record number, top position, bottom position, gap to next record

**Diagnostic Output Format**:

| Record | Top (pt) | Bottom (pt) | Height (pt) | Gap to Next (mm) | Status |
|--------|----------|-------------|-------------|------------------|--------|
| 1 | 0 | 85.04 | 85.04 | 0.50 | OK |
| 2 | 86.46 | 171.50 | 85.04 | 0.51 | OK |
| 3 | 172.95 | 257.99 | 85.04 | 0.49 | OK |

### Implementation Sequence

**Phase 1: Image Fitting**
- Fit all images to frames (existing logic)
- Ensures consistent starting state

**Phase 2: Layout Processing**
- Execute text shrinking, positioning (existing logic)
- Complete all auto-layout operations

**Phase 3: Record Detection**
- Identify all data merge records
- Map each record to its page items

**Phase 4: Boundary Measurement**
- Calculate visual bounds per record
- Store top/bottom positions

**Phase 5: Offset Calculation**
- Compute required vertical offsets
- Account for cumulative drift

**Phase 6: Movement Application**
- Apply offsets using move() or transform()
- Execute in single pass

**Phase 7: Validation**
- Re-measure gaps
- Log results

### Configuration Parameters

| Parameter | Current Value | Recommended Value | Rationale |
|-----------|---------------|-------------------|-----------|
| GAP_MM | 0.5 | 0.5 | Maintain specified gap |
| Measurement Method | geometricBounds | visibleBounds | Includes visual effects |
| Movement Method | geometricBounds assignment | move() or transform() | Avoids auto-layout interference |
| Correction Timing | Before layout | After layout | Prevents layout operations from changing gaps |
| Bounds Rounding | 0.1pt | None | Rounding introduces cumulative error |

### Key Algorithm Changes

**Change 1: Replace Y-Position Clustering**

Remove:
- Y-position rounding and clustering logic
- "Largest cluster" detection
- Per-page item grouping

Replace with:
- Simple page-based iteration
- Treat all items on page as one record
- Use page boundaries as record delimiters

**Change 2: Move Gap Correction to End**

Current sequence:
1. Fit images
2. Apply gap correction
3. Process layout

New sequence:
1. Fit images
2. Process layout
3. Force fit images again
4. Apply gap correction (final step)

**Change 3: Use Transform-Based Movement**

Current method:
- Modify geometricBounds array directly
- Recalculate all four coordinates

New method:
- Use item.move([0, offset]) for simple vertical shift
- Or use transform() for grouped items

**Change 4: Eliminate Bounds Rounding**

Current:
- Rounds Y-positions to 0.1pt for clustering

New:
- Use exact floating-point values
- Only round for final validation display

### Success Criteria

| Criterion | Target | Measurement Method |
|-----------|--------|--------------------|
| Gap Accuracy | 0.5mm ± 0.05mm | Measure with validation function after script completion |
| Gap Consistency | All gaps within ± 0.05mm of each other | Calculate standard deviation of all gaps |
| Visual Alignment | No visible misalignment | Manual inspection of output |
| Processing Time | < 5 seconds per 100 records | Time script execution |
| No Layout Breakage | All images, text, prices intact | Verify no overflows, missing images, or displaced elements |

### Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Move() method not available in InDesign 2023 | Low | High | Test method existence; fallback to transform() |
| Transform creates unexpected rotation | Low | Medium | Use identity matrix with only Y-translation |
| Page boundaries don't align with records | Medium | High | Add validation to detect multi-record pages |
| Layout operations run after gap correction | Medium | High | Ensure gap correction is absolute final step |
| Decimal precision loss in point conversion | Low | Low | Use consistent mmToPt() function throughout |

## Expected Outcome

After implementing this design:

1. All record gaps will measure exactly 0.5mm (±0.05mm tolerance)
2. Gap accuracy will not degrade across multiple records
3. Layout operations will not interfere with gap spacing
4. The script will provide diagnostic output confirming gap measurements
5. Visual inspection will show consistent, uniform spacing between all records
