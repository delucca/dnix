# frozen_string_literal: true

# Reads a LayOut document: paper, layers, auto-text, and every entity of each page with its address. Changes nothing.
# args: {
#   "layout" => "C:/Projects/house/sheets/house-R01.layout",
#   "pages" => "2,5-7",       # optional; counts from 1; without it every page and the shared entities
#   "detail" => true,         # optional; fonts and sizes; a dimension's four points, scale and measured length, flagged
#                             # when its text disagrees; table widths, heights and cells; strokes and fills; a
#                             # viewport's turn, mirror, line weight and clip
#   "points" => [ { "page" => 3, "i" => 0, "model_mm" => [[0, 0, 0], [1000, 0, 0]] } ],
#                             # optional; where these model points land on paper through that viewport
#   "out" => "C:/Projects/house/check/inspect-R01.json"  # optional; writes the reply there, a new file
# }
# Each entity has "i", its address on the page: an index, or [i, j] for member j of group i. layout_edit takes the same
# address, with this reply's kind, frame_mm and, for a dimension, text as its "seen".

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'layout_kit.rb')

kit = SUBridge::Kit
lk = SUBridge::LayoutKit
path = kit.fetch(@args, 'layout')
raise "no LayOut document at #{path}" unless File.file?(path)
raise "#{@args['out']} already exists: choose another name, a file is never replaced" if @args['out'] && File.exist?(@args['out'])

document = Layout::Document.open(path)
detail = @args['detail'] ? true : false
round = ->(points) { points.map { |x, y| [x.round(2), y.round(2)] } }

describe = lambda do |entity, address|
  signature = lk.signature(entity, address)
  layer = lk.layer_of(entity)
  info = { i: address, kind: signature['kind'], layer: layer && layer.name, frame_mm: signature['frame_mm'] }
  info[:locked] = true if entity.locked?
  case entity
  when Layout::SketchUpModel
    info[:scene] = entity.scenes[entity.current_scene]
    info[:perspective] = entity.perspective?
    info[:scale] = entity.perspective? ? nil : entity.scale
    info[:render] = lk.render_name(entity.render_mode)
    info[:camera_modified] = entity.camera_modified?
    info[:tags_modified] = entity.layers_modified?
    info[:style_modified] = entity.style_modified?
    if detail
      transformation = entity.transformation
      turn = transformation && lk.turn(transformation.to_a)
      info[:rotation] = turn && turn['rotation']
      info[:mirrored] = turn && turn['mirrored']
      info[:line_weight] = entity.line_weight
      info[:background] = entity.display_background?
      clip = entity.clip_mask
      info[:clip_mm] = clip && kit.frame_mm(clip.bounds)
    end
  when Layout::FormattedText
    info[:text] = detail ? signature['text'] : signature['text'][0, 200]
    if detail
      style = entity.style
      info.merge!(font: style.font_family, size_pt: style.font_size, bold: style.text_bold, color: signature['text_color'])
    end
  when Layout::LinearDimension
    info[:text] = signature['text']
    if detail
      points = lk.paper_points(entity)
      length = lk.measured_mm(points, entity.scale)
      words = entity.style.get_sub_style(Layout::Style::DIMENSION_TEXT)
      info.merge!(points_mm: round.call(points), scale: entity.scale, auto_scale: entity.auto_scale?,
                  custom_text: entity.custom_text?, length_mm: length && length.round(1),
                  font: words.font_family, size_pt: words.font_size)
      info[:disagrees] = true if lk.disagrees?(signature['text'], length)
    end
  when Layout::Table
    info[:rows] = signature['rows']
    info[:columns] = signature['columns']
    if detail
      info[:columns_mm] = (0...signature['columns']).map { |c| kit.millimetres(entity.get_column(c).width) }
      info[:rows_mm] = (0...signature['rows']).map { |r| kit.millimetres(entity.get_row(r).height) }
      info[:cells] = (0...signature['rows']).map do |r|
        (0...signature['columns']).map do |c|
          words = entity[r, c].data
          words && words.plain_text
        end
      end
    end
  when Layout::Path, Layout::Rectangle, Layout::Ellipse
    if detail
      info[:stroke_pt] = entity.style.stroke_width
      info[:stroke] = signature['stroke']
      info[:fill] = signature['fill']
    end
  end
  info
end

entities = lambda do |collection|
  list = []
  groups = {}
  lk.entries(collection).each do |address, entity|
    info = describe.call(entity, address)
    if address.is_a?(Array)
      (groups[address[0]][:members] ||= []) << info
    else
      groups[address] = info
      list << info
    end
  end
  list
end

all_pages = lk.items(document.pages)
numbers = @args['pages'] ? lk.page_numbers(@args['pages'], all_pages.size) : (1..all_pages.size).to_a
paper = document.page_info
result = {
  layout: path,
  paper_mm: [kit.millimetres(paper.width), kit.millimetres(paper.height)],
  layers: lk.items(document.layers).map { |layer| { name: layer.name, shared: layer.shared?, locked: layer.locked? } },
  auto_text: lk.items(document.auto_text_definitions).map { |definition| { name: definition.name, tag: definition.tag } },
  pages: numbers.map do |number|
    page = all_pages[number - 1]
    { number: number, name: page.name, entities: entities.call(page.nonshared_entities) }
  end
}
result[:shared] = entities.call(document.shared_entities) unless @args['pages']

if @args['points']
  result[:points] = @args['points'].map do |request|
    number = Integer(kit.fetch(request, 'page'))
    page = all_pages[number - 1] || raise("the document has #{all_pages.size} pages, not #{number}")
    address = request['i']
    found = lk.entries(page.nonshared_entities).find { |candidate, _| candidate == address }
    viewport = found && found[1]
    raise "page #{number} has no viewport at i=#{address.inspect}" unless viewport.is_a?(Layout::SketchUpModel)

    # model_to_paper_point answers from the last render.
    viewport.render if viewport.render_needed?
    placed = kit.fetch(request, 'model_mm').map do |point|
      spot = viewport.model_to_paper_point(kit.point3d(point))
      [(spot.x * SUBridge::Kit::MM_PER_INCH).round(2), (spot.y * SUBridge::Kit::MM_PER_INCH).round(2)]
    end
    { page: number, i: address, scene: viewport.scenes[viewport.current_scene], model_mm: request['model_mm'], paper_mm: placed }
  end
end

@args['out'] ? kit.write_json(@args['out'], result).merge(pages: result[:pages].size) : result
