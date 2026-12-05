# frozen_string_literal: true

# Reads every group and component down to a depth, with world boxes in mm, and every material with its area.
#
# Changes nothing. The reply's "modified" holds the flag before and after the call. It walks every face: a 570 MB
# model took 100 s (SketchUp 2026.1, Windows), so pass "seconds" and "out" on a large model.
#
# Per container: path of names, persistent id, definition, tag, depth, hidden (its own flag or a hidden parent's; tag
# visibility belongs to the active scene, so it is not counted), world box, face count, its material, its three most
# used face materials, the definition's description, and for simple solids near the top the plan corners of its faces.
# Per material: area, floor area (faces facing up) and wall area (vertical faces) in m2, the z range of its floors,
# texture size in mm and file, and colour. A face with no material counts under its nearest container's material.
#
# args: {
#   "depth" => 3,        # containers deeper than this are walked for materials but not listed
#   "min_mm" => 40,      # below the top level, containers whose largest side is smaller are not listed
#   "corners" => 60,     # most plan corners per container
#   "seconds" => 240,    # stops listing containers after this long and replies "partial": true
#   "file" => "C:/Projects/house/other.skp",  # optional: a saved model to read instead of the open one; never
#                                             # the open model's own file
#   "out" => "C:/Projects/house/survey.json"  # optional: write the result there (a new file) and reply with counts
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
modified = model.modified?
depth_limit = (@args['depth'] || 3).to_i
min_mm = (@args['min_mm'] || 40).to_f
corner_limit = (@args['corners'] || 60).to_i
deadline = Time.now + (@args['seconds'] || 240).to_f
kit.new_file(@args['out']) if @args['out']

container = ->(entity) { entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
world_box = lambda do |definition, transformation|
  box = Geom::BoundingBox.new
  local = definition.bounds
  8.times { |index| box.add(local.corner(index).transform(transformation)) } unless local.empty?
  box
end

survey = lambda do |root|
  containers = []
  materials = Hash.new { |hash, key| hash[key] = { area: 0.0, floor: 0.0, wall: 0.0, zmin: nil, zmax: nil } }
  partial = false
  square_metre = 0.0254**2

  walk = lambda do |entities, transformation, path, depth, inherited, hidden|
    entities.each do |entity|
      if entity.is_a?(Sketchup::Face)
        next if hidden

        material = entity.material || inherited
        record = materials[material ? material.display_name : '(no material)']
        area = entity.area(transformation) * square_metre
        record[:area] += area
        normal = entity.normal.transform(transformation)
        normal.normalize! if normal.valid?
        if normal.z > 0.99
          record[:floor] += area
          z = kit.millimetres(entity.vertices.first.position.transform(transformation).z)
          record[:zmin] = z if record[:zmin].nil? || z < record[:zmin]
          record[:zmax] = z if record[:zmax].nil? || z > record[:zmax]
        elsif normal.z.abs < 0.01
          record[:wall] += area
        end
        next
      end
      next unless container.call(entity)

      if Time.now > deadline
        partial = true
        next
      end
      definition = entity.definition
      placed = transformation * entity.transformation
      box = world_box.call(definition, placed)
      size = box.empty? ? 0.0 : [box.width, box.height, box.depth].max.to_f * SUBridge::Kit::MM_PER_INCH
      faces = definition.entities.grep(Sketchup::Face)
      off = hidden || entity.hidden?
      names = path + [kit.display_name(entity)]
      if depth <= depth_limit && (depth == 1 || size >= min_mm)
        used = Hash.new(0)
        faces.first(300).each { |face| used[face.material ? face.material.display_name : '-'] += 1 }
        item = {
          path: names, id: entity.persistent_id, definition: definition.name, tag: entity.layer.name, depth: depth,
          hidden: off, box: kit.box_mm(box), faces: faces.size,
          material: entity.material ? entity.material.display_name : nil,
          face_materials: used.sort_by { |_, count| -count }.first(3).map(&:first),
          description: definition.description.to_s[0, 200]
        }
        if depth <= 2 && faces.size.between?(1, 400)
          corners = faces.flat_map(&:vertices).uniq.map do |vertex|
            point = vertex.position.transform(placed)
            [kit.millimetres(point.x).round, kit.millimetres(point.y).round]
          end
          item[:corners] = corners.uniq.first(corner_limit)
        end
        containers << item
      end
      walk.call(definition.entities, placed, names, depth + 1, entity.material || inherited, off)
    end
  end

  walk.call(root, Geom::Transformation.new, [], 1, nil, false)

  {
    partial: partial,
    containers: containers,
    materials: materials.map do |name, record|
      material = model.materials.find { |candidate| candidate.display_name == name }
      texture = material && material.texture
      {
        name: name,
        area_m2: record[:area].round(2), floor_m2: record[:floor].round(2), wall_m2: record[:wall].round(2),
        floor_z_mm: [record[:zmin], record[:zmax]],
        texture_mm: texture ? [kit.millimetres(texture.width), kit.millimetres(texture.height)] : nil,
        texture_file: texture ? File.basename(texture.filename.to_s) : nil,
        color: material ? material.color.to_a.first(3) : nil
      }
    end.sort_by { |item| -item[:area_m2] }
  }
end

result = { title: model.title }
if @args['file']
  file = @args['file']
  before = model.definitions.size
  result = { title: File.basename(file), file: file }.merge(kit.with_file(file) { |definition| survey.call(definition.entities) })
  result[:definitions] = { before: before, after: model.definitions.size }
else
  result.merge!(survey.call(model.entities))
end
result[:modified] = { before: modified, after: model.modified? }

if @args['out']
  written = kit.write_json(@args['out'], result)
  written.merge(containers: result[:containers].size, materials: result[:materials].size, partial: result[:partial],
                modified: result[:modified])
else
  result
end
