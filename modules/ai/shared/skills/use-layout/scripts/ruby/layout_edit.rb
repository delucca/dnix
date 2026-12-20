# frozen_string_literal: true

# Edits a copy of a LayOut document into a new file: removes, moves, restyles or rewrites entities, and adds new ones.
# The source is opened as a template and never written. Nothing is saved unless every "seen" and every "count" matches.
# args: {
#   "source" => "C:/Projects/house/sheets/house.layout",       # read, never written
#   "output" => "C:/Projects/house/sheets/R04/house.layout",   # must not exist
#   "paper_mm" => [420, 297],                                    # optional
#   "auto_text" => { "Revision" => "R04" },                      # optional; custom auto-text, created when missing
#   "model" => "C:/Projects/house/house.skp",   # for viewports in "add"; give it always: without it the open
#                                               # model's saved file is used, whichever project that is
#   "defaults" => { "font" => "Arial", "text_pt" => 7, "layers" => { "text" => "Notes" } },  # optional; as in
#                                               # layout_build, for "add"
#   "pages" => [ {
#     "page" => 15,       # a number from 1, a page name, or "shared" for the entities every page shows
#     "seen" => [["SketchUpModel", [25.0, 15.0, 370.0, 230.0]], ["FormattedText", [25.0, 250.0, 60.2, 4.1]]],
#                         # optional; each top-level entity's kind and frame_mm, in layout_inspect's order
#     "ops" => [
#       { "op" => "remove", "i" => 12, "seen" => { "kind" => "Table", "frame_mm" => [22.8, 35.7, 101.0, 40.0] } },
#       { "op" => "move", "match" => { "kind" => "Ellipse", "near_mm" => [120.5, 80.2], "count" => 3 }, "by_mm" => [0, 5] },
#       { "op" => "text", "i" => 3, "seen" => { "kind" => "FormattedText", "frame_mm" => [25.0, 10.0, 80.0, 6.0] },
#         "words" => "LIGHTING PLAN", "font" => "Arial", "size_pt" => 14, "bold" => true, "color" => [0, 0, 0],
#         "anchor" => "top_left", "at_mm" => [25, 12] },
#       { "op" => "dimension", "i" => [9, 0],
#         "seen" => { "kind" => "LinearDimension", "frame_mm" => [120.1, 60.0, 20.0, 4.2], "text" => "0.78" },
#         "text" => "0,78", "points_mm" => [[120.1, 64.2], [140.1, 64.2], [120.1, 61.0], [140.1, 61.0]],
#         "style" => { "stroke_pt" => 0.4, "color" => [255, 0, 0], "arrow" => "slash", "arrow_size" => 2,
#                      "font" => "Arial", "size_pt" => 8, "text_color" => [64, 64, 64], "bold" => false } },
#       { "op" => "table", "i" => 7, "seen" => { "kind" => "Table", "frame_mm" => [200.0, 20.0, 92.0, 10.0] },
#         "cells" => [[1, 2, "4"]], "size_pt" => 6, "columns_mm" => [12, 60, 20], "rows_mm" => [5, 5], "at_mm" => [200, 20] },
#       { "op" => "style", "match" => { "kind" => "Path", "color" => [30, 150, 60], "count" => 2 },
#         "stroke_pt" => 0.5, "color" => [0, 0, 0], "fill" => [230, 230, 230], "dash" => "dash" }
#     ],
#     "layer" => "Title block",  # optional; every added item goes on this layer, created when missing; required on "shared"
#     "add" => { "texts" => [{ "text" => "R04", "at" => [400, 285] }] }  # the items of a layout_build page
#   } ],
#   "export" => { "png_folder" => "C:/Projects/house/check/R04", "dpi" => 170, "pages" => "15" }  # optional, as in layout_build
# }
# An op addresses an entity by "i" from layout_inspect with its "seen" (kind and frame_mm, and a dimension's text), or by
# "match" with a "count", the keys of layout_build's "remove". "text" keeps the "anchor" corner where it was unless
# "at_mm" places it; "dimension" with "points_mm" sets start and end connection points, then start and end extent
# points, and disconnects the dimension, keeping its scale; "fill" => false removes a fill; "dash" also takes "solid".
# Viewports move first; then each dimension asked to move is placed by its four points.
# The reply counts each op and lists every dimension nobody asked to change whose text, scale or length moved.

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'layout_kit.rb')

kit = SUBridge::Kit
lk = SUBridge::LayoutKit
lk.layer_names(@args['defaults'])
source = kit.fetch(@args, 'source')
output = kit.fetch(@args, 'output')
raise "no LayOut document at #{source}" unless File.file?(source)
raise "#{output} already exists: choose another name, an existing file is never replaced" if File.exist?(output)

problems = lk.export_problems(@args['export'])
raise "nothing was saved: #{problems.join('; ')}" unless problems.empty?

document = Layout::Document.new(source)
pages = lk.items(document.pages)
layers = lk.items(document.layers)
specs = kit.fetch(@args, 'pages')

# Everything is resolved and checked before the first change.
plans = specs.each_with_index.map do |spec, n|
  label = spec['page']
  page = nil
  if label.is_a?(Integer)
    unless label.between?(1, pages.size)
      problems << "pages[#{n}]: the document has #{pages.size} pages, not #{label}"
      next
    end
    page = pages[label - 1]
  elsif label != 'shared'
    named = pages.select { |candidate| candidate.name == label.to_s }
    unless named.size == 1
      problems << "pages[#{n}]: #{named.size} pages are named #{label.inspect}"
      next
    end
    page = named.first
  end
  where = label == 'shared' ? 'shared' : "page #{label.is_a?(Integer) ? label : "#{pages.index(page) + 1} (#{label})"}"
  entries = lk.entries(page ? page.nonshared_entities : document.shared_entities)
  signatures = entries.map { |address, entity| lk.signature(entity, address) }
  problems.concat(lk.page_seen_problems(signatures, spec['seen'], where)) if spec['seen']
  resolved, more = lk.plan_ops(signatures, spec['ops'] || [], where)
  problems.concat(more)
  layer = nil
  if spec['layer']
    layer = layers.find { |candidate| candidate.name == spec['layer'] }
    problems << "#{where}: layer #{spec['layer'].inspect} is #{layer.shared? ? '' : 'not '}shared" if layer && layer.shared? != page.nil?
  elsif page.nil? && spec['add']
    problems << 'shared: "add" needs "layer", the shared layer the items go on'
  end
  { spec: spec, page: page, where: where, entries: entries, ops: resolved, layer: layer }
end
raise "nothing was saved: #{problems.join('; ')}" unless problems.empty?

paper = ->(x, y) { Geom::Point2d.new(kit.inches(x), kit.inches(y)) }
shift = ->(dx, dy) { Geom::Transformation2d.translation(Geom::Vector2d.new(kit.inches(dx), kit.inches(dy))) }
near = ->(a, b) { a.flatten.zip(b.flatten).all? { |u, v| (u - v).abs <= 0.15 } }
setters = %i[start_connection_point= end_connection_point= start_extent_point= end_extent_point=]
# Set twice, as the scripts this comes from did; why one pass was not enough is not recorded.
put = lambda do |dimension, points, passes = 2|
  passes.times { setters.zip(points).each { |setter, (x, y)| dimension.public_send(setter, paper.call(x, y)) } }
end
colour = ->(values) { Sketchup::Color.new(*values) }
restyle = lambda do |style, item, color_key|
  style.font_family = item['font'] if item['font']
  style.font_size = item['size_pt'].to_f if item['size_pt']
  style.text_bold = item['bold'] ? true : false if item.key?('bold')
  style.text_color = colour.call(item[color_key]) if item[color_key]
  style
end
corner = lambda do |frame, name|
  x, y, width, height = frame
  { 'top_left' => [x, y], 'top_right' => [x + width, y], 'bottom_left' => [x, y + height],
    'bottom_right' => [x + width, y + height], 'center' => [x + width / 2.0, y + height / 2.0] }.fetch(name)
end

change = {
  'text' => lambda do |entity, op|
    anchor = op['anchor'] || 'top_left'
    was = corner.call(kit.frame_mm(entity.bounds), anchor)
    style = entity.style
    if op['words']
      # New words reset the style, so the one read before goes back on.
      entity.plain_text = op['words']
      entity.grow_mode = Layout::FormattedText::GROW_MODE_UNBOUNDED
    end
    entity.apply_style(restyle.call(style, op, 'color'))
    now = corner.call(kit.frame_mm(entity.bounds), anchor)
    to = op['at_mm'] || was
    entity.transform!(shift.call(to[0] - now[0], to[1] - now[1]))
  end,
  'table' => lambda do |entity, op|
    rows, columns = entity.dimensions
    (op['cells'] || []).each do |row, column, words|
      data = entity[row, column].data
      if data && !data.plain_text.to_s.strip.empty?
        style = data.style
        data.plain_text = words
        data.apply_style(style)
        entity[row, column].data = data
      else
        donor = (0...rows).map { |r| entity[r, column].data }.find { |cell| cell && !cell.plain_text.to_s.strip.empty? }
        raise "cell [#{row}, #{column}] is empty and no cell of its column has words to take the style from: nothing was saved" unless donor

        fresh = Layout::FormattedText.new(words, Geom::Point2d.new(0, 0), Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)
        fresh.apply_style(donor.style)
        entity[row, column].data = fresh
      end
    end
    if op['size_pt']
      rows.times do |r|
        columns.times do |c|
          data = entity[r, c].data
          next unless data && !data.plain_text.to_s.strip.empty?

          style = data.style
          style.font_size = op['size_pt'].to_f
          data.apply_style(style)
          entity[r, c].data = data
        end
      end
    end
    (op['columns_mm'] || []).each_with_index { |width, c| entity.get_column(c).width = kit.inches(width) }
    (op['rows_mm'] || []).each_with_index { |height, r| entity.get_row(r).height = kit.inches(height) }
    if op['at_mm']
      x, y, = kit.frame_mm(entity.bounds)
      entity.transform!(shift.call(op['at_mm'][0] - x, op['at_mm'][1] - y))
    end
  end,
  'style' => lambda do |entity, op|
    style = entity.style
    style.stroke_width = op['stroke_pt'].to_f if op['stroke_pt']
    if op['color']
      style.stroked = true
      style.stroke_color = colour.call(op['color'])
    end
    if op.key?('fill')
      style.solid_filled = op['fill'] ? true : false
      style.fill_color = colour.call(op['fill']) if op['fill']
    end
    style.stroke_pattern = lk.dash(op['dash']) if op['dash']
    entity.style = style
  end,
  'dimension' => lambda do |entity, op|
    if op['points_mm']
      scale = entity.scale
      entity.disconnect
      entity.auto_scale = false
      entity.scale = scale
      put.call(entity, op['points_mm'])
    end
    lk.replace_words(entity, op['text'].to_s) if op['text']
    if op['style']
      style = entity.style
      lk.dimension_lines(style, op['style'])
      words = op['style'].slice('font', 'size_pt', 'bold', 'text_color')
      unless words.empty?
        style.set_sub_style(Layout::Style::DIMENSION_TEXT, restyle.call(style.get_sub_style(Layout::Style::DIMENSION_TEXT), words, 'text_color'))
      end
      entity.style = style
      # Custom words carry their own style, so they take the new one too.
      if entity.custom_text? && !words.empty?
        own = entity.text
        own.apply_style(restyle.call(own.style, words, 'text_color'))
        entity.text = own
      end
    end
  end
}

# The state of every dimension on the pages this edit touches, kept with the entity: addresses shift once anything is removed.
before = {}
plans.each do |plan|
  plan[:entries].each do |address, entity|
    before[[plan[:where], address]] = [entity, lk.dimension_state(entity)] if entity.is_a?(Layout::LinearDimension)
  end
end

if @args['paper_mm']
  width, height = @args['paper_mm']
  document.page_info.width = kit.inches(width)
  document.page_info.height = kit.inches(height)
end
(@args['auto_text'] || {}).each do |name, value|
  definitions = document.auto_text_definitions
  definition = lk.items(definitions).find { |candidate| candidate.name == name }
  definition ||= definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)
  definition.custom_text = value.to_s
end

# Locked layers and entities open for the edit and close again after it.
relock_layers = []
relock_entities = []
plans.each do |plan|
  by_address = plan[:entries].to_h
  plan[:ops].flat_map { |entry| entry['targets'] }.uniq.each do |address|
    entity = by_address[address]
    layer = lk.layer_of(entity)
    if layer && layer.locked?
      layer.locked = false
      relock_layers << layer
    end
    next unless entity.locked?

    entity.locked = false
    relock_entities << [[plan[:where], address], entity]
  end
  if plan[:layer] && plan[:layer].locked?
    plan[:layer].locked = false
    relock_layers << plan[:layer]
  end
end

model_path = nil
skp = lambda do
  model_path ||= @args['model'] || kit.saved_model_path
  raise "no model file at #{model_path}" unless File.file?(model_path)

  model_path
end
builder = lk::Builder.new(document, @args['defaults'])
builder.standard_layers if lk.standard_layers_needed?(plans.map { |plan| plan[:spec] })

counts = Hash.new(0)
asked = []
# Entity wrappers are compared by where they were, never by object: the API may hand out a new one each time.
removed = []
moved_dimensions = []
reports = plans.map do |plan|
  spec = plan[:spec]
  by_address = plan[:entries].to_h
  report = { page: spec['page'], name: plan[:page] ? plan[:page].name : 'shared', ops: [] }
  steps = plan[:ops].map { |entry| [entry['op'], entry['targets'].map { |address| [address, by_address[address]] }] }
  steps.each do |op, targets|
    counts[op['op']] += targets.size
    report[:ops] << { op: op['op'], i: targets.map(&:first) }
  end

  steps.reject { |op, _| %w[move remove].include?(op['op']) }.each do |op, targets|
    targets.each do |address, entity|
      change.fetch(op['op']).call(entity, op)
      asked << [plan[:where], address] if entity.is_a?(Layout::LinearDimension)
    end
  end

  moves = steps.select { |op, _| op['op'] == 'move' }.flat_map { |op, targets| targets.map { |address, entity| [address, entity, op['by_mm']] } }
  start = {}
  moves.each { |address, entity, _| start[address] = [lk.paper_points(entity), entity.text.display_text] if entity.is_a?(Layout::LinearDimension) }
  # A viewport carries the dimensions connected to it, so viewports move first and dimensions are judged afterwards.
  ordered = moves.sort_by { |_, entity, _| entity.is_a?(Layout::SketchUpModel) ? 0 : 1 }
  ordered.reject { |_, entity, _| entity.is_a?(Layout::LinearDimension) }.each { |_, entity, by| entity.transform!(shift.call(*by)) }
  ordered.select { |_, entity, _| entity.is_a?(Layout::LinearDimension) }.each do |address, entity, by|
    points, words = start[address]
    want = points.map { |x, y| [x + by[0], y + by[1]] }
    entity.transform!(shift.call(*by)) if near.call(lk.paper_points(entity), points)
    how = 'moved'
    unless near.call(lk.paper_points(entity), want)
      how = 'points'
      put.call(entity, want)
    end
    unless near.call(lk.paper_points(entity), want) && entity.text.display_text == words
      # Connected by one end, it was dragged by that end: let it go, keeping its scale, then place it.
      how = 'disconnected'
      scale = entity.scale
      entity.disconnect
      entity.auto_scale = false
      entity.scale = scale
      put.call(entity, want, 3)
    end
    how = 'wrong' unless near.call(lk.paper_points(entity), want) && entity.text.display_text == words
    asked << [plan[:where], address]
    moved_dimensions << { page: spec['page'], i: address, how: how, text: entity.text.display_text }
  end

  doomed = steps.select { |op, _| op['op'] == 'remove' }.flat_map { |_, targets| targets }
  gone = doomed.map(&:first).select { |address| address.is_a?(Integer) }
  doomed = doomed.reject { |address, _| address.is_a?(Array) && gone.include?(address[0]) }
  doomed.sort_by { |address, _| address.is_a?(Array) ? 0 : 1 }.each do |address, entity|
    if entity.is_a?(Layout::Group)
      lk.items(entity.entities).size.times { |j| removed << [plan[:where], [address, j]] }
    end
    removed << [plan[:where], address]
    document.remove_entity(entity)
    asked << [plan[:where], address]
  end

  if spec['add']
    layer = plan[:layer] || (spec['layer'] && builder.layer(spec['layer'], plan[:page].nil?))
    added = builder.add(plan[:page], spec['add'], skp: skp, fixed_layer: layer)
    report[:added] = added unless added[:viewports].empty? && added[:dimensions].empty?
  end
  report
end

relock_entities.each { |key, entity| entity.locked = true unless removed.include?(key) }
relock_layers.each { |layer| layer.locked = true }

after = {}
before.each { |key, (entity, _)| after[key] = lk.dimension_state(entity) unless removed.include?(key) }
changes = lk.dimension_changes(before.transform_values { |_, state| state }, after, asked + removed)

kit.new_file(output)
document.save(output)
result = {
  output: output, source: source, counts: counts, pages: reports, dimensions_moved: moved_dimensions,
  unasked_dimensions_changed: changes.map { |entry| entry.merge('page' => entry['i'][0], 'i' => entry['i'][1]) }
}
result[:exported] = lk.export(document, @args['export']) if @args['export']
result
