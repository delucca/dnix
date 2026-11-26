# frozen_string_literal: true

# Builds a new LayOut document from a specification and saves it under a name that does not exist yet.
# Pages follow the template's pages in order; pages beyond the template's are added at the end.
#
# A point is [x, y] in millimetres from the top left of the page, or [x, y, z] in model millimetres, which needs
# "viewport" on the item naming the "id" of a viewport of the same page.
#
# args: {
#   "output" => "C:/.../projeto-executivo-R00.layout",
#   "template" => "C:/.../prancha-a3.layout",   # optional; without it, "paper_mm" => [420, 297]
#   "model" => "C:/.../projeto.skp",            # optional; default is the open model, which must be saved
#   "auto_text" => { "Projeto" => "..." },      # custom auto-text definitions, created when the template lacks them
#   "viewports_below" => "Default",             # optional; puts the Viewports layer under this layer of the template
#   "defaults" => { "font" => "Arial", "text_pt" => 7, "stroke_pt" => 0.3, "color" => [40, 40, 40],
#                   "dimension_color" => [200, 40, 40], "units" => "m", "precision" => 0.01 },
#   "pages" => [ {
#     "name" => "03 Layout",
#     "insert_at" => 9,                 # a page beyond the template's moves to this position, counting from 1
#     "clear" => false,                 # true removes what the template page holds
#     "remove_kinds" => ["Image"],      # removes only these kinds of the template page: SketchUpModel, Image, Table...
#     "shift_existing" => { "by_mm" => [10, -40], "within_mm" => [0, 100, 160, 110] },  # moves what the template page holds
#     "viewports" => [ {
#       "id" => "planta", "scene" => "PL 03 Layout", "frame_mm" => [25, 15, 370, 230],
#       "scale" => 50,                  # 1:50; omitted keeps the scene camera, for perspectives
#       "view" => "front",              # optional standard view of the scene: top, bottom, front, back, left, right, iso
#       "anchor" => { "model" => [x, y, z], "at_mm" => [120, 80] },  # moves the drawing so this model point lands there
#       "render" => "vector",           # vector, hybrid or raster
#       "mirror" => false,              # true flips the viewport left to right, for ceiling plans
#       "rotate" => 0,                  # 90, 180 or 270 degrees clockwise on the sheet; frame_mm is the frame after turning
#       "background" => true,           # false leaves the paper showing behind the drawing
#       "clip_mm" => [30, 40, 300, 180], # crops the drawing to this page rectangle; the scene camera stays as it is
#       "title" => "PLANTA DE LAYOUT"   # optional title under the frame
#     } ],
#     "images" => [ { "path" => "C:/.../vista.png", "frame_mm" => [20, 20, 120, 80] } ],
#     "shapes" => [ { "kind" => "line", "points" => [[0, 0, 0], [1000, 0, 0]], "viewport" => "planta",
#                     "stroke_pt" => 0.3, "color" => [0, 0, 0], "fill" => [230, 230, 230], "dash" => "dash" } ],
#                   # kind: line (open), polygon (closed), rect ("frame_mm"), circle ("center", "radius_mm")
#     "dimensions" => [ { "viewport" => "planta", "from" => [0, 0, 0], "to" => [3000, 0, 0],
#                         "at" => [0, -400, 0],      # a point the dimension line passes through; or "offset_mm" => 8
#                         "text" => "3.00 vão" } ],  # optional text in place of the measured value
#     "labels" => [ { "viewport" => "planta", "target" => [500, 300, 900], "offset_mm" => [15, -10],
#                     "text" => "Cuba de embutir", "side" => "right" } ],
#     "texts" => [ { "text" => "...", "at" => [25, 250], "size_pt" => 10, "font" => "Arial", "bold" => false,
#                    "color" => [0, 0, 0], "anchor" => "top_left", "rotate" => 0 } ],
#     "tables" => [ { "at_mm" => [200, 20], "columns_mm" => [12, 60, 20], "row_mm" => 5, "header_rows" => 1,
#                     "rows" => [["Item", "Descrição", "Qtd"], ["01", "...", "2"]] } ]
#   } ]
# }
# The reply lists, for every page, each viewport's frame and each dimension's displayed value.

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
output = kit.new_file(kit.fetch(@args, 'output'))
skp = @args['model'] || kit.saved_model_path
raise "no model file at #{skp}" unless File.file?(skp)

template = @args['template']
raise "no template at #{template}" if template && !File.file?(template)

defaults = { 'text_pt' => 7.0, 'stroke_pt' => 0.3, 'color' => [40, 40, 40], 'dimension_color' => [200, 40, 40],
             'units' => 'm', 'precision' => 0.01 }.merge(@args['defaults'] || {})
render_modes = {
  'vector' => Layout::SketchUpModel::VECTOR_RENDER,
  'hybrid' => Layout::SketchUpModel::HYBRID_RENDER,
  'raster' => Layout::SketchUpModel::RASTER_RENDER
}
quarter_turns = { 0 => 0, 90 => 1, 180 => 2, 270 => 3 }
standard_views = {
  'top' => Layout::SketchUpModel::TOP_VIEW, 'bottom' => Layout::SketchUpModel::BOTTOM_VIEW,
  'front' => Layout::SketchUpModel::FRONT_VIEW, 'back' => Layout::SketchUpModel::BACK_VIEW,
  'left' => Layout::SketchUpModel::LEFT_VIEW, 'right' => Layout::SketchUpModel::RIGHT_VIEW,
  'iso' => Layout::SketchUpModel::ISO_VIEW
}
units = {
  'm' => Layout::Style::DECIMAL_METERS, 'cm' => Layout::Style::DECIMAL_CENTIMETERS, 'mm' => Layout::Style::DECIMAL_MILLIMETERS
}
dashes = {
  'dash' => Layout::Style::STROKE_PATTERN_DASH, 'dot' => Layout::Style::STROKE_PATTERN_DOT,
  'dash_dot' => Layout::Style::STROKE_PATTERN_DASH_DOT, 'short_dash' => Layout::Style::STROKE_PATTERN_SHORT_DASH
}
anchors = {
  'top_left' => Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT, 'top_center' => Layout::FormattedText::ANCHOR_TYPE_TOP_CENTER,
  'top_right' => Layout::FormattedText::ANCHOR_TYPE_TOP_RIGHT, 'center_left' => Layout::FormattedText::ANCHOR_TYPE_CENTER_LEFT,
  'center' => Layout::FormattedText::ANCHOR_TYPE_CENTER_CENTER, 'center_right' => Layout::FormattedText::ANCHOR_TYPE_CENTER_RIGHT,
  'bottom_left' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_LEFT, 'bottom_center' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_CENTER,
  'bottom_right' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_RIGHT
}
items = lambda do |collection|
  found = []
  collection.each { |item| found << item }
  found
end
colour = ->(values) { Sketchup::Color.new(*values) }
paper = ->(x_mm, y_mm) { Geom::Point2d.new(kit.inches(x_mm), kit.inches(y_mm)) }

document = template ? Layout::Document.new(template) : Layout::Document.new
unless template
  width, height = @args['paper_mm'] || [420, 297]
  document.page_info.width = kit.inches(width)
  document.page_info.height = kit.inches(height)
  # A document made from nothing has transparent paper, which exports as black.
  document.page_info.color = Sketchup::Color.new(255, 255, 255)
  document.page_info.print_paper_color = true
end

layer = lambda do |name|
  items.call(document.layers).find { |candidate| candidate.name == name } || document.layers.add(name, false)
end
viewport_layer = layer.call('Viewports')
drawing_layer = layer.call('IA desenho')
dimension_layer = layer.call('IA cotas')
text_layer = layer.call('IA textos')
if @args['viewports_below']
  above = items.call(document.layers).find { |candidate| candidate.name == @args['viewports_below'] }
  raise "no layer named #{@args['viewports_below'].inspect}" unless above

  document.layers.reorder(viewport_layer, document.layers.index(above))
end

# A point in page millimetres, from a page point or from a model point seen through a viewport.
locate = lambda do |point, item, viewports|
  next [point[0].to_f, point[1].to_f] if point.size == 2

  name = item['viewport']
  viewport = viewports[name]
  raise "a model point needs \"viewport\"; this page has #{viewports.keys.inspect}, not #{name.inspect}" unless viewport

  placed = viewport.model_to_paper_point(kit.point3d(point))
  [placed.x * SUBridge::Kit::MM_PER_INCH, placed.y * SUBridge::Kit::MM_PER_INCH]
end

stroke = lambda do |style, item|
  style.stroked = true
  style.stroke_width = (item['stroke_pt'] || defaults['stroke_pt']).to_f
  style.stroke_color = colour.call(item['color'] || defaults['color'])
  style.stroke_pattern = dashes.fetch(item['dash']) { raise "unknown dash #{item['dash'].inspect}" } if item['dash']
  style.solid_filled = !item['fill'].nil?
  style.fill_color = colour.call(item['fill']) if item['fill']
  style
end

write = lambda do |style, item|
  style.font_size = (item['size_pt'] || defaults['text_pt']).to_f
  family = item['font'] || defaults['font']
  style.font_family = family if family
  style.text_color = colour.call(item['color'] || defaults['color'])
  style.text_bold = true if item['bold']
  style.text_italic = true if item['italic']
  style
end

add_text = lambda do |page, item, viewports|
  x, y = locate.call(kit.fetch(item, 'at'), item, viewports)
  shift = item['offset_mm'] || [0, 0]
  anchor = anchors.fetch(item['anchor'] || 'top_left') { raise "unknown anchor #{item['anchor'].inspect}" }
  point = paper.call(x + shift[0], y + shift[1])
  text = Layout::FormattedText.new(kit.fetch(item, 'text').to_s, point, anchor)
  document.add_entity(text, text_layer, page)
  # add_entity resets a style set before it, so the style goes on afterwards.
  text.style = write.call(text.style, item)
  text.transform!(Geom::Transformation2d.rotation(point, item['rotate'].to_f * Math::PI / 180)) if item['rotate']
  text
end

add_shape = lambda do |page, item, viewports|
  kind = item['kind'] || 'line'
  entity =
    case kind
    when 'rect'
      Layout::Rectangle.new(kit.frame(kit.fetch(item, 'frame_mm')))
    when 'circle'
      x, y = locate.call(kit.fetch(item, 'center'), item, viewports)
      radius = kit.fetch(item, 'radius_mm').to_f
      Layout::Ellipse.new(kit.frame([x - radius, y - radius, radius * 2, radius * 2]))
    when 'line', 'polygon'
      points = kit.fetch(item, 'points').map { |point| paper.call(*locate.call(point, item, viewports)) }
      raise "a #{kind} needs at least two points" if points.size < 2

      path = Layout::Path.new(points[0], points[1])
      points.drop(2).each { |point| path.append_point(point) }
      path.close if kind == 'polygon'
      path
    else
      raise "unknown shape kind #{kind.inspect}"
    end
  document.add_entity(entity, drawing_layer, page)
  entity.style = stroke.call(entity.style, item)
  entity
end

add_dimension = lambda do |page, item, viewports, scales|
  ax, ay = locate.call(kit.fetch(item, 'from'), item, viewports)
  bx, by = locate.call(kit.fetch(item, 'to'), item, viewports)
  length = Math.hypot(bx - ax, by - ay)
  raise "a dimension from #{item['from'].inspect} to #{item['to'].inspect} has no length on the page" if length < 0.01

  # LayOut puts a positive height on this side of the direction of travel.
  normal = [(by - ay) / length, -(bx - ax) / length]
  height =
    if item['at']
      qx, qy = locate.call(item['at'], item, viewports)
      (qx - ax) * normal[0] + (qy - ay) * normal[1]
    else
      (item['offset_mm'] || 8).to_f
    end
  dimension = Layout::LinearDimension.new(paper.call(ax, ay), paper.call(bx, by), kit.inches(height))
  document.add_entity(dimension, dimension_layer, page)
  scale = item['scale'] || scales[item['viewport']]
  if scale
    dimension.auto_scale = false
    dimension.scale = 1.0 / scale.to_f
  end
  gap = kit.inches((item['gap_mm'] || 1.0).to_f)
  dimension.start_offset_length = gap
  dimension.end_offset_length = gap
  style = dimension.style
  unit = item['units'] || defaults['units']
  style.set_dimension_units(units.fetch(unit) { raise "unknown units #{unit.inspect}" }, (item['precision'] || defaults['precision']).to_f)
  style.suppress_dimension_units = true
  style.dimension_vertical_alignment = Layout::Style::DIMENSION_TEXT_ABOVE
  line_colour = colour.call(item['color'] || defaults['dimension_color'])
  [Layout::Style::DIMENSION_LINE, Layout::Style::DIMENSION_START_EXTENSION_LINE,
   Layout::Style::DIMENSION_END_EXTENSION_LINE, Layout::Style::DIMENSION_LEADER_LINE].each do |part|
    sub = style.get_sub_style(part)
    sub.stroke_width = (item['stroke_pt'] || defaults['stroke_pt']).to_f
    sub.stroke_color = line_colour
    if part == Layout::Style::DIMENSION_LINE
      sub.start_arrow_type = Layout::Style::ARROW_SLASH_RIGHT
      sub.end_arrow_type = Layout::Style::ARROW_SLASH_RIGHT
      sub.start_arrow_size = 1.5
      sub.end_arrow_size = 1.5
    end
    style.set_sub_style(part, sub)
  end
  style.set_sub_style(Layout::Style::DIMENSION_TEXT, write.call(style.get_sub_style(Layout::Style::DIMENSION_TEXT), item.reject { |key, _| key == 'color' }))
  dimension.style = style
  if item['text']
    # A new FormattedText keeps its own position and gets a leader to it; editing the placed one keeps LayOut's spot.
    # Replacing the words resets their style, so the style goes on afterwards.
    words = dimension.text
    words.plain_text = item['text'].to_s
    words.apply_style(write.call(words.style, item.reject { |key, _| key == 'color' }))
    dimension.custom_text = true
    dimension.text = words
    dimension.leader_line_type = Layout::LinearDimension::LEADER_LINE_TYPE_HIDDEN
  end
  dimension.text.display_text
end

# A callout: a dot on the target, a leader to the text and a shelf under its first line.
add_label = lambda do |page, item, viewports|
  tx, ty = locate.call(kit.fetch(item, 'target'), item, viewports)
  shift = item['offset_mm'] || [12, -8]
  ax = tx + shift[0]
  ay = ty + shift[1]
  left = (item['side'] || (shift[0].negative? ? 'left' : 'right')) == 'left'
  note = { 'text' => kit.fetch(item, 'text'), 'at' => [ax + (left ? -0.6 : 0.6), ay - 0.4],
           'anchor' => left ? 'bottom_right' : 'bottom_left' }.merge(item.slice('size_pt', 'font', 'bold', 'italic'))
  note['color'] = item['text_color'] if item['text_color']
  text = add_text.call(page, note, viewports)
  shelf = text.bounds.width * SUBridge::Kit::MM_PER_INCH + 1.2
  leader = Layout::Path.new(paper.call(tx, ty), paper.call(ax, ay))
  leader.append_point(paper.call(ax + (left ? -shelf : shelf), ay))
  document.add_entity(leader, drawing_layer, page)
  style = stroke.call(leader.style, item.reject { |key, _| key == 'fill' })
  style.solid_filled = false
  style.start_arrow_type = Layout::Style::ARROW_FILLED_CIRCLE
  style.start_arrow_size = 0.7
  leader.style = style
end

add_table = lambda do |page, item|
  rows = kit.fetch(item, 'rows')
  widths = kit.fetch(item, 'columns_mm')
  heights = item['row_mm'].is_a?(Array) ? item['row_mm'] : Array.new(rows.size, (item['row_mm'] || 5).to_f)
  raise "the table has #{rows.size} rows and #{heights.size} row heights" unless heights.size == rows.size

  x, y = kit.fetch(item, 'at_mm')
  table = Layout::Table.new(kit.frame([x, y, widths.sum, heights.sum]), rows.size, widths.size)
  document.add_entity(table, drawing_layer, page)
  header = (item['header_rows'] || 1).to_i
  rows.each_with_index do |row, row_index|
    raise "row #{row_index + 1} has #{row.size} cells, the table has #{widths.size} columns" unless row.size == widths.size

    row.each_with_index do |value, column_index|
      next if value.to_s.empty?

      words = Layout::FormattedText.new(value.to_s, Geom::Point2d.new(0, 0), Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)
      words.apply_style(write.call(words.style, item.merge('bold' => row_index < header)))
      table[row_index, column_index].data = words
    end
  end
  edge = lambda do |style|
    style.stroke_width = (item['stroke_pt'] || defaults['stroke_pt']).to_f
    style.stroke_color = colour.call(item['line_color'] || defaults['color'])
    style
  end
  widths.each_with_index do |width_mm, index|
    column = table.get_column(index)
    column.width = kit.inches(width_mm)
    column.left_edge_style = edge.call(column.left_edge_style)
    column.right_edge_style = edge.call(column.right_edge_style)
  end
  heights.each_with_index do |height_mm, index|
    row = table.get_row(index)
    row.height = kit.inches(height_mm)
    row.top_edge_style = edge.call(row.top_edge_style)
    row.bottom_edge_style = edge.call(row.bottom_edge_style)
  end
  table
end

(@args['auto_text'] || {}).each do |name, value|
  definitions = document.auto_text_definitions
  definition = items.call(definitions).find { |candidate| candidate.name == name }
  definition ||= definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)
  definition.custom_text = value.to_s
end

template_pages = items.call(document.pages)
report = kit.fetch(@args, 'pages').each_with_index.map do |spec, index|
  name = kit.fetch(spec, 'name')
  page = template_pages[index] || document.pages.add(name)
  page.name = name
  if spec['insert_at']
    raise "insert_at moves only pages added beyond the template's, not #{name.inspect}" if template_pages[index]

    document.pages.reorder(page, spec['insert_at'].to_i - 1)
  end
  existing = template_pages[index] ? items.call(page.nonshared_entities) : []
  kind_of = ->(entity) { entity.class.name.split('::').last }

  doomed = spec['clear'] ? existing : existing.select { |entity| (spec['remove_kinds'] || []).include?(kind_of.call(entity)) }
  doomed.each { |entity| document.remove_entity(entity) }
  existing -= doomed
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

  viewports = {}
  scales = {}
  frames = (spec['viewports'] || []).map do |item|
    frame_mm = kit.fetch(item, 'frame_mm')
    turns = quarter_turns.fetch((item['rotate'] || 0).to_i) { raise "rotate must be 0, 90, 180 or 270, not #{item['rotate'].inspect}" }
    centre_mm = [frame_mm[0] + frame_mm[2] / 2.0, frame_mm[1] + frame_mm[3] / 2.0]
    centre = paper.call(*centre_mm)
    # A quarter turn swaps width and height, so the viewport starts with them swapped around the same centre.
    placed_mm = turns.odd? ? [centre_mm[0] - frame_mm[3] / 2.0, centre_mm[1] - frame_mm[2] / 2.0, frame_mm[3], frame_mm[2]] : frame_mm
    viewport = Layout::SketchUpModel.new(skp, kit.frame(placed_mm))
    document.add_entity(viewport, viewport_layer, page)
    scene = kit.fetch(item, 'scene')
    scene_index = viewport.scenes.index(scene)
    unless scene_index
      # add_entity links the viewport to the copy of the model the template already stores for this path.
      raise "no scene named #{scene.inspect} in #{File.basename(skp)} as the template stores it: save the model after creating scenes; when it is saved, the template keeps an older copy, so open the template in LayOut, update that reference (File > Document Setup > References) and save it, or build without the template" if template

      raise "the model file has no scene named #{scene.inspect}: save the model after creating scenes"
    end

    viewport.current_scene = scene_index
    viewport.view = standard_views.fetch(item['view']) { raise "unknown view #{item['view'].inspect}" } if item['view']
    if item['scale']
      viewport.perspective = false
      viewport.scale = 1.0 / item['scale'].to_f
      viewport.preserve_scale_on_resize = true
    end
    viewport.render_mode = render_modes.fetch(item['render'] || 'vector') { raise "unknown render mode #{item['render'].inspect}" }
    viewport.display_background = false if item['background'] == false
    # Mirror before turning, so a mirrored ceiling plan lands in the orientation of the plan turned the same way.
    viewport.transform!(Geom::Transformation2d.scaling(centre, -1.0, 1.0)) if item['mirror']
    viewport.transform!(Geom::Transformation2d.rotation(centre, turns * Math::PI / 2)) unless turns.zero?
    if item['anchor']
      # model_to_paper_point answers from the last render: after a view or scale change it still maps the old camera.
      viewport.render if viewport.render_needed?
      target = Geom::Point3d.new(*kit.fetch(item['anchor'], 'model').map { |value| value.to_f.mm })
      now = viewport.model_to_paper_point(target)
      wanted = paper.call(*kit.fetch(item['anchor'], 'at_mm'))
      viewport.transform!(Geom::Transformation2d.translation(Geom::Vector2d.new(wanted.x - now.x, wanted.y - now.y)))
    end
    viewport.clip_mask = Layout::Rectangle.new(kit.frame(item['clip_mm'])) if item['clip_mm']
    viewport.render if viewport.render_needed?
    if item['id']
      viewports[item['id']] = viewport
      scales[item['id']] = item['scale']
    end

    if item['title']
      label = item['scale'] ? "#{item['title']}\nESC 1:#{item['scale']}" : item['title']
      add_text.call(page, { 'text' => label, 'at' => [frame_mm[0], frame_mm[1] + frame_mm[3] + 3], 'size_pt' => 12 }, viewports)
    end
    { scene: scene, scale: item['scale'], frame_mm: kit.frame_mm(viewport.bounds) }
  end

  (spec['images'] || []).each do |item|
    path = kit.fetch(item, 'path')
    raise "no image at #{path}" unless File.file?(path)

    document.add_entity(Layout::Image.new(path, kit.frame(kit.fetch(item, 'frame_mm'))), drawing_layer, page)
  end
  # Tables go under the shapes, so a symbol drawn in a cell stays visible.
  (spec['tables'] || []).each { |item| add_table.call(page, item) }
  (spec['shapes'] || []).each { |item| add_shape.call(page, item, viewports) }
  values = (spec['dimensions'] || []).map { |item| add_dimension.call(page, item, viewports, scales) }
  (spec['labels'] || []).each { |item| add_label.call(page, item, viewports) }
  (spec['texts'] || []).each do |item|
    item = item.merge('at' => item['at_mm']) if item['at_mm'] && !item['at']
    add_text.call(page, item, viewports)
  end
  { page: name, from_template: !template.nil? && !template_pages[index].nil?, removed: doomed.size, viewports: frames, dimensions: values }
end

document.save(output)
{ output: output, model: skp, pages: report }
