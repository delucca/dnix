# frozen_string_literal: true

# Moves top-level objects to tags, inside one undoable operation. Objects are named by the persistent id
# that model_info lists. A tag that does not exist is created, in "folder" when one is given.
# args: {
#   "folder" => "Executivo",             # optional tag folder for the tags this call creates
#   "only_from" => "Layer0",             # optional; an object on any other tag is left where it is
#   "assign" => [ { "tag" => "Executivo - Marcenaria", "ids" => [122102153, 122104052] } ]
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
assignments = kit.fetch(@args, 'assign')
only_from = @args['only_from']

kit.operation('Move objects to tags') do |model|
  objects = model.entities.select { |entity| entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
  by_id = objects.to_h { |entity| [entity.persistent_id, entity] }
  folder = nil
  if @args['folder']
    folder = model.layers.folders.find { |candidate| candidate.name == @args['folder'] }
    folder ||= model.layers.add_folder(@args['folder'])
  end

  assignments.map do |item|
    name = kit.fetch(item, 'tag')
    tag = model.layers.find { |candidate| candidate.name == name }
    created = tag.nil?
    if created
      tag = model.layers.add(name)
      folder.add_layer(tag) if folder
    end

    moved = 0
    skipped = []
    kit.fetch(item, 'ids').each do |id|
      entity = by_id[id]
      if entity.nil?
        skipped << { id: id, why: 'no top-level object has this id' }
      elsif only_from && entity.layer.name != only_from
        skipped << { id: id, why: "already on tag #{entity.layer.name}" }
      else
        entity.layer = tag
        moved += 1
      end
    end
    { tag: name, created: created, moved: moved, skipped: skipped }
  end
end
