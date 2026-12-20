# frozen_string_literal: true

# Writes PNG images of the SketchUp view: one image, or one per scene of a list, from a scene, a camera or a view.
#
# Changes the camera, and the active scene when it selects one, while it works; never objects. Every file is new: an
# existing file is never replaced. Unless "stay" is true it puts back the camera, and when it selected a scene, also
# the scene that was selected, every tag's and tag folder's visibility, and the active section plane at the top level.
# Selecting a scene applies that scene's saved style, so two things cannot come back after one: style settings the
# user changed without saving them to a scene, and, when no scene was selected before, the style the view had.
#
# One image: "path", optionally with "scene", "camera" or "view". A set: "folder" (new, or empty) with "scenes", one
# image per scene named "<nn> <scene name>.png"; a "camera" or "view" given with a set applies to every scene, so each
# image shows that scene's tags and style from one camera. A set before a change and a set after it, compared by the
# hashes, show which scenes the change touched.
#
# Per image: the scene selected for it (none when taken from the view as found), path, size in pixels and SHA-256.
# "identical" lists the groups of images that came out the same, "scene" is the scene active at the end, and
# "modified" holds the model's flag before and after the call.
#
# args: {
#   "path" => "C:/Projects/house/views/kitchen.png",   # one image; or
#   "folder" => "C:/Projects/house/views/before",      # a set, with:
#   "scenes" => ["Plan 03", "Kitchen wall A"],         # scene names, or "all"
#   "match" => " Iso$",                                # with "all": only scenes whose name matches (regex)
#   "skip" => "^Old",                                  # with "all": leave out scenes whose name matches (regex)
#   "scene" => "Plan 03",                              # with "path": switch to this scene first
#   "camera" => { "eye_mm" => [-2600, 9300, 3600], "target_mm" => [900, 9300, 3900], "up" => [0, 0, 1],
#                 "perspective" => true, "fov" => 60 },        # or "perspective" => false with "height_mm" => 4000
#   "view" => "iso",                                   # instead of a camera: iso, top, bottom, front, back, left,
#                                                      # right, framed on the whole model
#   "width" => 1600,                                   # pixels; the height follows the view's proportions
#   "stay" => false                                    # true leaves the last scene and camera active
# }

require 'digest'

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
modified = model.modified?
view = model.active_view
width = (@args['width'] || 1600).to_i
directions = {
  'iso' => [Geom::Vector3d.new(1, -1, 0.5), Z_AXIS],
  'top' => [Geom::Vector3d.new(0, 0, 1), Y_AXIS],
  'bottom' => [Geom::Vector3d.new(0, 0, -1), Y_AXIS],
  'front' => [Geom::Vector3d.new(0, -1, 0), Z_AXIS],
  'back' => [Geom::Vector3d.new(0, 1, 0), Z_AXIS],
  'left' => [Geom::Vector3d.new(-1, 0, 0), Z_AXIS],
  'right' => [Geom::Vector3d.new(1, 0, 0), Z_AXIS]
}

scene_named = lambda do |name|
  model.pages.find { |page| page.name == name } || raise(ArgumentError, "no scene named #{name.inspect}")
end

camera_from = lambda do |values|
  perspective = values.key?('perspective') ? values['perspective'] : true
  camera = Sketchup::Camera.new(kit.point3d(kit.fetch(values, 'eye_mm')), kit.point3d(kit.fetch(values, 'target_mm')),
                                Geom::Vector3d.new(*(values['up'] || [0, 0, 1])), perspective)
  if perspective
    camera.fov = (values['fov'] || 35).to_f
  else
    camera.height = kit.inches(kit.fetch(values, 'height_mm'))
  end
  camera
end

aim = lambda do
  if @args['camera']
    view.camera = camera_from.call(@args['camera'])
  elsif @args['view']
    direction, up = directions.fetch(@args['view']) { raise ArgumentError, "unknown view #{@args['view'].inspect}" }
    target = model.bounds.center
    distance = [model.bounds.diagonal.to_f, 1.0].max * 2
    view.camera = Sketchup::Camera.new(target.offset(direction, distance), target, up, false)
    view.zoom_extents
  end
end

shoot = lambda do |path, scene|
  height = (width * view.vpheight / view.vpwidth.to_f).round
  raise "SketchUp could not write #{path}" unless view.write_image(filename: path, width: width, height: height, antialias: true)

  { scene: scene, path: path, size: [width, height], sha256: Digest::SHA256.file(path).hexdigest }
end

safe = ->(name) { name.gsub(%r{[\\/:*?"<>|]}, '_').strip }

if @args['folder']
  folder = kit.fetch(@args, 'folder')
  wanted = kit.fetch(@args, 'scenes')
  pages =
    if wanted == 'all'
      match = @args['match'] && Regexp.new(@args['match'])
      skip = @args['skip'] && Regexp.new(@args['skip'])
      model.pages.select { |page| (match.nil? || match =~ page.name) && (skip.nil? || skip !~ page.name) }
    else
      wanted.map { |name| scene_named.call(name) }
    end
  raise ArgumentError, 'no scene to take' if pages.empty?

  targets = pages.each_with_index.map do |page, index|
    [page, File.join(folder, format('%02d %s.png', index + 1, safe.call(page.name)))]
  end
else
  path = kit.fetch(@args, 'path')
  targets = [[@args['scene'] ? scene_named.call(@args['scene']) : nil, path]]
end

found_page = model.pages.selected_page
camera = view.camera
found_camera = [camera.eye, camera.target, camera.up, camera.perspective?,
                camera.perspective? ? camera.fov : camera.height]
selects = targets.any? { |page, _| page }
if selects
  all_folders = lambda do |folders|
    folders.flat_map { |folder| [folder] + all_folders.call(folder.respond_to?(:folders) ? folder.folders : []) }
  end
  found_tags = model.layers.map { |tag| [tag, tag.visible?] }
  found_folders = all_folders.call(model.layers.respond_to?(:folders) ? model.layers.folders : [])
                             .map { |folder| [folder, folder.visible?] }
  found_plane = model.entities.active_section_plane
  found_layer = model.active_layer
end
kit.new_folder(@args['folder']) if @args['folder']
targets.each { |_, file| kit.new_file(file) }

images = []
begin
  targets.each do |page, file|
    kit.select_page(page) if page
    aim.call
    images << shoot.call(file, page ? page.name : nil)
  end
ensure
  unless @args['stay']
    if selects
      kit.select_page(found_page) if found_page
      folders_to_fix = found_folders.reject { |folder, visible| folder.visible? == visible }
      tags_to_fix = found_tags.reject { |tag, visible| tag.visible? == visible }
      unless folders_to_fix.empty? && tags_to_fix.empty?
        # Hiding the active tag, or a folder that holds it, misbehaves: Untagged is active while visibility comes back.
        model.active_layer = model.layers[0]
        folders_to_fix.each { |folder, visible| folder.visible = visible }
        tags_to_fix.each { |tag, visible| tag.visible = visible }
        model.active_layer = found_layer if found_layer
      end
      model.entities.active_section_plane = found_plane unless model.entities.active_section_plane == found_plane
    end
    eye, target, up, perspective, size = found_camera
    restored = Sketchup::Camera.new(eye, target, up, perspective)
    if perspective
      restored.fov = size
    else
      restored.height = size
    end
    view.camera = restored
  end
end

identical = images.group_by { |image| image[:sha256] }.values.select { |group| group.size > 1 }
                  .map { |group| group.map { |image| image[:scene] || image[:path] } }
{
  images: images,
  identical: identical,
  scene: model.pages.selected_page ? model.pages.selected_page.name : nil,
  modified: { before: modified, after: model.modified? }
}
