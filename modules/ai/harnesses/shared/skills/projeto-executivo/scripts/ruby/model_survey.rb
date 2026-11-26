# frozen_string_literal: true

# Reads the model in depth: every group and component down to "depth" with its box in world millimetres, the plan
# corners of simple solids such as walls, and every material with the area it covers. Changes nothing.
# args: { "depth" => 3, "min_mm" => 40, "corners" => 60, "seconds" => 240 }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
depth_limit = (@args['depth'] || 3).to_i
min_mm = (@args['min_mm'] || 40).to_f
corner_limit = (@args['corners'] || 60).to_i
deadline = Time.now + (@args['seconds'] || 240).to_f

container = ->(entity) { entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
world_box = lambda do |definition, transformation|
  box = Geom::BoundingBox.new
  local = definition.bounds
  8.times { |index| box.add(local.corner(index).transform(transformation)) } unless local.empty?
  box
end

containers = []
materials = Hash.new { |hash, key| hash[key] = { area: 0.0, floor: 0.0, wall: 0.0, zmin: nil, zmax: nil } }
partial = false
square_metre = 0.0254**2

walk = lambda do |entities, transformation, path, depth, inherited, hidden|
  entities.each do |entity|
    if entity.is_a?(Sketchup::Face)
      next if hidden

      material = entity.material || inherited
      record = materials[material ? material.display_name : '(sem material)']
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
    names = path + [entity.name.empty? ? definition.name : entity.name]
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

walk.call(model.entities, Geom::Transformation.new, [], 1, nil, false)

{
  title: model.title,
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
