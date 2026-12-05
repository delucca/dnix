# frozen_string_literal: true

# Reads the open model's tags, scenes with their cameras, styles, section planes, guides, objects and extensions.
#
# Changes nothing. The reply's "modified" holds the flag before and after the call.
#
# Per scene: what it saves, its style, its camera (eye and target in mm, up, parallel with "height_mm" or perspective
# with "fov"), the tags and tag folders it hides, and the section planes it remembers. Per section plane at the top
# level: its persistent id, a point on it and its normal, and "same_name_as" listing the ids of other planes with the
# same name, since a name shared by several planes cannot pick one.
#
# args: {
#   "limit" => 200   # most top-level objects and guides listed; the totals count them all
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
modified = model.modified?
limit = (@args['limit'] || 200).to_i
round = ->(values, places) { values.to_a.map { |value| value.to_f.round(places) } }

tags = model.layers.map do |tag|
  folder = tag.respond_to?(:folder) && tag.folder ? tag.folder.name : nil
  { name: tag.name, folder: folder, visible: tag.visible? }
end

camera_of = lambda do |camera|
  facts = { eye_mm: kit.point_mm(camera.eye), target_mm: kit.point_mm(camera.target), up: round.call(camera.up, 3),
            perspective: camera.perspective? }
  if camera.perspective?
    facts[:fov] = camera.fov.round(2)
  else
    facts[:height_mm] = kit.millimetres(camera.height)
  end
  facts
end

scenes = model.pages.each_with_index.map do |page, index|
  planes = page.respond_to?(:active_section_planes) ? (page.active_section_planes || []) : []
  folders = page.respond_to?(:layer_folders) ? (page.layer_folders || []) : []
  {
    index: index,
    name: page.name,
    description: page.description,
    saves_camera: page.use_camera?,
    saves_tags: page.use_hidden_layers?,
    saves_style: page.use_rendering_options?,
    saves_section_planes: page.use_section_planes?,
    style: page.style ? page.style.name : nil,
    camera: camera_of.call(page.camera),
    hidden_tags: (page.layers || []).map(&:name),
    hidden_tag_folders: folders.map(&:name),
    section_planes: planes.map { |plane| { name: plane.name, id: plane.persistent_id } }
  }
end

top_planes = model.entities.grep(Sketchup::SectionPlane)
planes = top_planes.map do |plane|
  a, b, c, d = plane.get_plane
  same = top_planes.select { |other| other != plane && other.name == plane.name }.map(&:persistent_id)
  { name: plane.name, id: plane.persistent_id, symbol: plane.symbol, active: plane.active?,
    point_mm: [a, b, c].map { |value| kit.millimetres(-d * value) }, normal: [a, b, c].map { |value| value.round(4) },
    same_name_as: same }
end

# A guide draws as a dashed line in every LayOut viewport that looks along it, an infinite one across the whole view.
guide_kinds = [Sketchup::ConstructionLine, Sketchup::ConstructionPoint]
count_guides = ->(entities) { entities.count { |entity| guide_kinds.any? { |kind| entity.is_a?(kind) } } }
in_definitions = model.definitions.reject(&:image?).select { |definition| definition.instances.any? }
                      .map { |definition| { definition: definition.name, guides: count_guides.call(definition.entities) } }
                      .select { |entry| entry[:guides].positive? }
top_lines = model.entities.grep(Sketchup::ConstructionLine).first(limit).map do |line|
  { at_mm: kit.point_mm(line.position), direction: round.call(line.direction, 3), tag: line.layer.name,
    hidden: line.hidden?, id: line.persistent_id }
end
guides = {
  shown_in_current_style: !model.rendering_options['HideConstructionGeometry'],
  top_level: count_guides.call(model.entities),
  top_level_lines: top_lines,
  in_definitions: in_definitions.first(limit)
}

containers = model.entities.select { |entity| entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
objects = containers.first(limit).map do |entity|
  {
    kind: entity.is_a?(Sketchup::Group) ? 'group' : 'component',
    name: kit.display_name(entity),
    definition: entity.definition.name,
    tag: entity.layer.name,
    hidden: entity.hidden?,
    persistent_id: entity.persistent_id,
    bounds_mm: kit.box_mm(entity.bounds)
  }
end

extensions = Sketchup.extensions.map do |extension|
  { name: extension.name, version: extension.version, loaded: extension.loaded? }
end

{
  title: model.title,
  path: model.path,
  modified: { before: modified, after: model.modified? },
  bounds_mm: kit.box_mm(model.bounds),
  active_scene: model.pages.selected_page ? model.pages.selected_page.name : nil,
  tags: tags,
  scenes: scenes,
  styles: model.styles.map(&:name),
  active_style: model.styles.selected_style ? model.styles.selected_style.name : nil,
  section_planes: planes,
  guides: guides,
  loose_geometry: model.entities.count { |entity| entity.is_a?(Sketchup::Edge) || entity.is_a?(Sketchup::Face) },
  objects_total: containers.size,
  objects: objects,
  extensions: extensions
}
