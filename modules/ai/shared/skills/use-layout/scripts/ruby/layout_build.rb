# frozen_string_literal: true

# Builds a new LayOut document from a page list, saves it under a name that does not exist yet, and can export it.
# Changes nothing in the model and never writes the template. Pages follow the template's pages in order; pages beyond
# the template's are added at the end.
#
# A point is [x, y] in millimetres from the top left of the page, or [x, y, z] in model millimetres, which needs
# "viewport" on the item naming the "id" of a viewport of the same page.
#
# args: {
#   "output" => "C:/Projects/house/sheets/house-R01.layout",
#   "template" => "C:/Projects/office/a3-template.layout",  # optional; without it, "paper_mm" => [420, 297]
#   "model" => "C:/Projects/house/house.skp",   # give it always: without it the open model's saved file is used,
#                                               # and another project open in SketchUp gives the wrong drawings
#   "auto_text" => { "Project" => "..." },      # custom auto-text definitions, created when the template lacks them
#   "viewports_below" => "Default",             # optional; puts the Viewports layer under this layer of the template
#   "defaults" => { "font" => "Arial", "text_pt" => 7, "stroke_pt" => 0.3, "color" => [40, 40, 40],
#                   "dimension_color" => [200, 40, 40], "units" => "m", "precision" => 0.01,
#                   "decimal_mark" => ",",      # optional; dimension values rewritten with this mark, as fixed text
#                   "layers" => { "drawing" => "Annotations" } },  # optional; names any of the four layers written:
#                                 # viewports (Viewports), drawing (AI drawing), dimensions (AI dimensions), text (AI text)
#   "export" => { "png_folder" => "C:/Projects/house/check/R01", "dpi" => 170,  # optional; from the saved document,
#                 "pdf" => "C:/Projects/house/sheets/house-R01.pdf", "quality" => "high", "pages" => "1,3-5" },
#                                               # the folder is created and must not hold files
#   "pages" => [ {
#     "name" => "03 Floor plan",
#     "insert_at" => 9,                 # a page beyond the template's moves to this position, counting from 1
#     "clear" => false,                 # true removes what the template page holds
#     "remove_kinds" => ["Image"],      # removes only these kinds of the template page: SketchUpModel, Image, Table...
#     "remove" => [ { "kind" => "Ellipse", "near_mm" => [120.5, 80.2], "count" => 3 },
#                   { "kind" => "Table", "frame_mm" => [22.8, 35.7, 101.0, 40.0], "count" => 1 },
#                   { "kind" => "FormattedText", "text" => "PENDANT HEIGHTS", "count" => 1 },
#                   { "kind" => "Path", "color" => [30, 150, 60], "count" => 2 } ],
#                   # removes entities of the template page, members of groups included: near_mm is the centre of the
#                   # frame, text the start of the words, color a stroke, fill or text colour, within_mm the tolerance
#                   # (0.5). Each must find exactly "count" entities, or nothing is built and the reply says what each found
#     "shift_existing" => { "by_mm" => [10, -40], "within_mm" => [0, 100, 160, 110] },  # moves what the template page holds
#     "viewports" => [ {
#       "id" => "plan", "scene" => "Floor plan", "frame_mm" => [25, 15, 370, 230],
#       "scale" => 50,                  # 1:50; omitted keeps the scene camera, for perspectives
#       "view" => "front",              # optional standard view of the scene: top, bottom, front, back, left, right, iso
#       "anchor" => { "model" => [x, y, z], "at_mm" => [120, 80] },  # moves the drawing so this model point lands there
#       "render" => "vector",           # vector, hybrid or raster
#       "mirror" => false,              # true flips the viewport left to right, for ceiling plans
#       "rotate" => 0,                  # 90, 180 or 270 degrees clockwise on the sheet; frame_mm is the frame after turning
#       "background" => true,           # false leaves the paper showing behind the drawing
#       "clip_mm" => [30, 40, 300, 180], # crops the drawing to this page rectangle; with anchor and scale, leave out
#                                       # frame_mm and the routine makes the frame large enough to hold the clip
#       "title" => "FLOOR PLAN"         # optional title under the frame, with the scale under it
#     } ],
#     "images" => [ { "path" => "C:/Projects/house/view.png", "frame_mm" => [20, 20, 120, 80] } ],
#     "shapes" => [ { "kind" => "line", "points" => [[0, 0, 0], [1000, 0, 0]], "viewport" => "plan",
#                     "stroke_pt" => 0.3, "color" => [0, 0, 0], "fill" => [230, 230, 230], "dash" => "dash" } ],
#                   # kind: line (open), polygon (closed), rect ("frame_mm"), circle ("center", "radius_mm")
#     "dimensions" => [ { "viewport" => "plan", "from" => [0, 0, 0], "to" => [3000, 0, 0],
#                         "at" => [0, -400, 0],      # a point the dimension line passes through; or "offset_mm" => 8
#                         "text" => "3.00 span" } ], # optional text in place of the measured value
#     "labels" => [ { "viewport" => "plan", "target" => [500, 300, 900], "offset_mm" => [15, -10],
#                     "text" => "Undermount sink", "side" => "right" } ],
#     "texts" => [ { "text" => "...", "at" => [25, 250], "size_pt" => 10, "font" => "Arial", "bold" => false,
#                    "color" => [0, 0, 0], "anchor" => "top_left", "rotate" => 0 } ],
#     "tables" => [ { "at_mm" => [200, 20], "columns_mm" => [12, 60, 20], "row_mm" => 5, "header_rows" => 1,
#                     "rows" => [["Item", "Description", "Qty"], ["01", "...", "2"]] } ]
#   } ]
# }
# The reply lists, for every page, what each "remove" matched, each viewport's frame and each dimension's displayed
# value, and the exported files.

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'layout_kit.rb')

kit = SUBridge::Kit
lk = SUBridge::LayoutKit
lk.layer_names(@args['defaults'])
output = kit.new_file(kit.fetch(@args, 'output'))
skp = @args['model'] || kit.saved_model_path
raise "no model file at #{skp}" unless File.file?(skp)

template = @args['template']
raise "no template at #{template}" if template && !File.file?(template)

problems = lk.export_problems(@args['export'])
raise "nothing was built: #{problems.join('; ')}" unless problems.empty?

document = template ? Layout::Document.new(template) : Layout::Document.new
unless template
  width, height = @args['paper_mm'] || [420, 297]
  document.page_info.width = kit.inches(width)
  document.page_info.height = kit.inches(height)
  # A document made from nothing has transparent paper, which exports as black.
  document.page_info.color = Sketchup::Color.new(255, 255, 255)
  document.page_info.print_paper_color = true
end

builder = lk::Builder.new(document, @args['defaults'])
viewport_layer = builder.standard_layers.first
if @args['viewports_below']
  above = lk.items(document.layers).find { |candidate| candidate.name == @args['viewports_below'] }
  raise "no layer named #{@args['viewports_below'].inspect}" unless above

  document.layers.reorder(viewport_layer, document.layers.index(above))
end

(@args['auto_text'] || {}).each do |name, value|
  definitions = document.auto_text_definitions
  definition = lk.items(definitions).find { |candidate| candidate.name == name }
  definition ||= definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)
  definition.custom_text = value.to_s
end

template_pages = lk.items(document.pages)
specs = kit.fetch(@args, 'pages')

# Every "remove" is checked before anything is built, so a mismatch costs no rendering.
problems = []
removals = specs.each_with_index.map do |spec, index|
  next [] unless spec['remove']

  page = template_pages[index]
  unless page
    problems << "page #{index + 1} (#{spec['name']}): remove applies to a page of the template, and this one is new"
    next []
  end
  entries = lk.entries(page.nonshared_entities)
  signatures = entries.map { |address, entity| lk.signature(entity, address) }
  found, more = lk.select_all(signatures, spec['remove'], "page #{index + 1} (#{page.name})")
  problems.concat(more)
  wanted = found.flatten.map { |signature| signature['i'] }.uniq
  entries.select { |address, _| wanted.include?(address) }.map { |address, entity| [address, entity, lk.summary(lk.signature(entity, address))] }
end
raise "nothing was built: #{problems.join('; ')}" unless problems.empty?

report = specs.each_with_index.map do |spec, index|
  name = kit.fetch(spec, 'name')
  page = template_pages[index] || document.pages.add(name)
  page.name = name
  if spec['insert_at']
    raise "insert_at moves only pages added beyond the template's, not #{name.inspect}" if template_pages[index]

    document.pages.reorder(page, spec['insert_at'].to_i - 1)
  end
  existing = template_pages[index] ? lk.items(page.nonshared_entities) : []
  doomed = spec['clear'] ? existing : existing.select { |entity| (spec['remove_kinds'] || []).include?(lk.kind(entity)) }
  gone = doomed.map { |entity| existing.index(entity) }
  matched = removals[index].reject { |address, _, _| gone.include?(address.is_a?(Array) ? address[0] : address) }
  # Members first, so no member is removed after its group.
  matched.sort_by { |address, _, _| address.is_a?(Array) ? 0 : 1 }.each { |_, entity, _| document.remove_entity(entity) }
  doomed.each { |entity| document.remove_entity(entity) }
  existing -= doomed
  existing -= matched.map { |_, entity, _| entity }
  if spec['shift_existing']
    dx, dy = kit.fetch(spec['shift_existing'], 'by_mm')
    within = spec['shift_existing']['within_mm']
    existing.each do |entity|
      if within
        corner = entity.bounds.upper_left
        x = kit.millimetres(corner.x)
        y = kit.millimetres(corner.y)
        next unless x >= within[0] && y >= within[1] && x <= within[0] + within[2] && y <= within[1] + within[3]
      end
      entity.transform!(Geom::Transformation2d.translation(Geom::Vector2d.new(kit.inches(dx), kit.inches(dy))))
    end
  end

  added = builder.add(page, spec, skp: skp, template: !template.nil?)
  { page: name, from_template: !template.nil? && !template_pages[index].nil?, removed: doomed.size + matched.size,
    matched: matched.map { |_, _, summary| summary }, viewports: added[:viewports], dimensions: added[:dimensions] }
end

document.save(output)
result = { output: output, model: skp, pages: report }
result[:exported] = lk.export(document, @args['export']) if @args['export']
result
