# frozen_string_literal: true

# Creates or replaces scenes in the open model from a list, in one undoable step: view, camera, plane, tags, style.
#
# Changes the model in one undo step and never saves. A scene that already exists is kept unless its entry says
# "replace": true. Each scene saves camera, tag visibility, style and section planes. Section planes and tags made
# after a scene still show in it, so make every plane before the first scene that should not show it. Unless "stay"
# is true it ends, in the same undo step, on the scene selected when it started, with that scene's saved tags, style,
# plane and camera; with no scene selected then, the view stays as the last entry left it. The reply's "scene" names
# the scene active at the end.
#
# args: {
#   "expect_model" => "house.skp",          # optional: refuse unless the open model's path ends with this
#   "stay" => false,                        # true stays on the last scene this call selected
#   "scenes" => [ {
#     "name" => "Plan 03 Layout", "description" => "LAYOUT PLAN",
#     "base" => "Ground floor plan",        # an existing scene to start from: its camera, plane, tags and style
#     "view" => "top",                      # top, bottom, front, back, left, right, or keep (the current camera);
#                                           # with "base", a direction keeps the base camera's target and zoom
#     "camera" => { "eye_mm" => [0, -9000, 1500], "target_mm" => [0, 0, 1500], "up" => [0, 0, 1], "height_mm" => 3200 },
#                                           # a camera given outright, in place of "view": parallel with "height_mm"
#                                           # (how much of the model shows from top to bottom), or
#                                           # "perspective" => true with "fov" in degrees (default 35)
#     "section" => { "name" => "Plan cut", "point_mm" => [0, 0, 1500], "normal" => [0, 0, -1] },
#                                           # a new plane; its normal points to the side that stays. Or
#                                           # { "use_id" => 123456 } for a plane by persistent id (model_info lists
#                                           # them), { "use" => "plane name" } when no other plane has that name,
#                                           # or "none"; omitted keeps the active one
#     "tags_only" => ["Walls - existing"],  # every other tag is hidden in this scene; untagged objects still show
#     "tags_off" => ["Loose furniture"],    # hidden on top of the current visibility
#     "style" => "Drawing lines",           # a style already in the model
#     "replace" => false
#   } ]
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
specs = kit.fetch(@args, 'scenes')
kit.expect_model(@args)
flags = PAGE_USE_CAMERA | PAGE_USE_RENDERING_OPTIONS | PAGE_USE_LAYER_VISIBILITY | PAGE_USE_SECTION_PLANES | PAGE_USE_HIDDEN
directions = {
  'top' => [Geom::Vector3d.new(0, 0, 1), Y_AXIS],
  'bottom' => [Geom::Vector3d.new(0, 0, -1), Y_AXIS],
  'front' => [Geom::Vector3d.new(0, -1, 0), Z_AXIS],
  'back' => [Geom::Vector3d.new(0, 1, 0), Z_AXIS],
  'left' => [Geom::Vector3d.new(-1, 0, 0), Z_AXIS],
  'right' => [Geom::Vector3d.new(1, 0, 0), Z_AXIS]
}

# Hiding the active tag makes another one active, and hiding a folder that holds it fails without a word.
set_tags = lambda do |model, names|
  missing = names - model.layers.map(&:name)
  raise "no tag named #{missing.join(', ')}" unless missing.empty?

  model.active_layer = model.layers[0]
  model.layers.each_with_index { |tag, index| tag.visible = index.zero? || names.include?(tag.name) }
end

hide_tags = lambda do |model, names|
  missing = names - model.layers.map(&:name)
  raise "no tag named #{missing.join(', ')}" unless missing.empty?

  model.active_layer = model.layers[0]
  model.layers.each { |tag| tag.visible = false if names.include?(tag.name) }
end

open_base = lambda do |model, name|
  base = model.pages.find { |page| page.name == name }
  raise "no scene named #{name.inspect}" unless base

  kit.select_page(base)
end

set_section = lambda do |model, section|
  if section == 'none'
    model.entities.active_section_plane = nil
  elsif section['use_id']
    plane = kit.entity(section['use_id'])
    raise "entity #{section['use_id']} is a #{plane.typename}, not a section plane" unless plane.is_a?(Sketchup::SectionPlane)

    plane.activate
  elsif section['use']
    planes = model.entities.grep(Sketchup::SectionPlane).select { |candidate| candidate.name == section['use'] }
    raise "no section plane named #{section['use'].inspect}" if planes.empty?
    if planes.size > 1
      raise "#{planes.size} section planes are named #{section['use'].inspect} (ids #{planes.map(&:persistent_id).join(', ')}): " \
            'pass "use_id"'
    end

    planes.first.activate
  else
    point = kit.point3d(kit.fetch(section, 'point_mm'))
    plane = model.entities.add_section_plane(point, Geom::Vector3d.new(*kit.fetch(section, 'normal')))
    raise 'SketchUp could not create the section plane' unless plane

    plane.name = section['name'].to_s
    plane.activate
  end
end

set_view = lambda do |model, name, framed|
  direction, up = directions.fetch(name) { raise "unknown view #{name.inspect}" }
  distance = [model.bounds.diagonal.to_f, 1.0].max * 2
  current = model.active_view.camera
  if framed && !current.perspective?
    camera = Sketchup::Camera.new(current.target.offset(direction, distance), current.target, up, false)
    camera.height = current.height
    model.active_view.camera = camera
  else
    target = model.bounds.center
    model.active_view.camera = Sketchup::Camera.new(target.offset(direction, distance), target, up, false)
    model.active_view.zoom_extents
  end
end

set_camera = lambda do |model, values|
  perspective = values['perspective'] ? true : false
  camera = Sketchup::Camera.new(kit.point3d(kit.fetch(values, 'eye_mm')), kit.point3d(kit.fetch(values, 'target_mm')),
                                Geom::Vector3d.new(*(values['up'] || [0, 0, 1])), perspective)
  if perspective
    camera.fov = (values['fov'] || 35).to_f
  else
    camera.height = kit.inches(kit.fetch(values, 'height_mm'))
  end
  model.active_view.camera = camera
end

found = kit.model.pages.selected_page

made = kit.operation('Create scenes') do |model|
  results = specs.map do |spec|
    name = kit.fetch(spec, 'name')
    existing = model.pages.find { |page| page.name == name }
    next({ name: name, result: 'kept: already exists' }) if existing && !spec['replace']

    open_base.call(model, spec['base']) if spec['base']
    style = nil
    if spec['style']
      style = model.styles.find { |candidate| candidate.name == spec['style'] }
      raise "no style named #{spec['style'].inspect}" unless style

      model.styles.selected_style = style unless model.styles.selected_style == style
    end
    set_tags.call(model, spec['tags_only']) if spec['tags_only']
    hide_tags.call(model, spec['tags_off']) if spec['tags_off']
    set_section.call(model, spec['section']) if spec['section']
    set_view.call(model, spec['view'], !spec['base'].nil?) unless spec['view'].nil? || spec['view'] == 'keep'
    set_camera.call(model, spec['camera']) if spec['camera']

    page = existing || model.pages.add(name, flags)
    page.update(flags) if existing
    page.use_style = style if style
    page.description = spec['description'].to_s if spec['description']
    { name: page.name, result: existing ? 'replaced' : 'created' }
  end
  kit.select_page(found) if found && !@args['stay']
  results
end

active = kit.model.pages.selected_page
{ scenes: made, scene: active ? active.name : nil }
