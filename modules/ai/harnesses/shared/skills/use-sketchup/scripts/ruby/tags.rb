# frozen_string_literal: true

# Moves groups and components at any depth to tags, and can show those tags in chosen scenes only, in one undo step.
#
# Changes the model in one undo step and never saves. Objects are named by persistent id, as model_info and find list
# them. A tag that does not exist is created, in "folder" when one is given. An object inside a group or component is
# changed in its definition, so every copy of that definition changes with it: such an object is moved only when
# every definition above it, up to the top level, has one instance, or when "shared" is true.
#
# "visible_in" makes every tag this call names show in the chosen scenes and hides it in every other scene that saves
# tag visibility. A scene that hides the tag's folder still hides the tag: "folder_hidden_in" lists those.
#
# args: {
#   "expect_model" => "house.skp",       # optional: refuse unless the open model's path ends with this
#   "folder" => "Lighting",              # optional tag folder for the tags this call creates
#   "only_from" => "Layer0",             # optional; an object on any other tag is left where it is
#   "shared" => false,                   # true also moves objects inside definitions that have several copies
#   "assign" => [ { "tag" => "Living - Pendant", "ids" => [122102153, 122104052] } ],
#   "visible_in" => { "match" => " Iso$" }   # optional: scenes whose name matches (regex), or
#                                            # { "scenes" => ["Living Iso", "Kitchen Iso"] }
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
assignments = kit.fetch(@args, 'assign')
only_from = @args['only_from']
shared = @args['shared'] ? true : false
kit.expect_model(@args)

# The first definition above the entity with more or fewer than one instance, and its count; nil when every one has one.
shared_above = lambda do |entity|
  owner = entity.parent
  while owner.is_a?(Sketchup::ComponentDefinition)
    return [owner, owner.instances.size] unless owner.instances.size == 1

    owner = owner.instances.first.parent
  end
  nil
end

kit.operation('Move objects to tags') do |model|
  folder = nil
  if @args['folder']
    folder = model.layers.folders.find { |candidate| candidate.name == @args['folder'] }
    folder ||= model.layers.add_folder(@args['folder'])
  end

  created = []
  named = []
  results = assignments.map do |item|
    name = kit.fetch(item, 'tag')
    tag = model.layers.find { |candidate| candidate.name == name }
    if tag.nil?
      tag = model.layers.add(name)
      folder.add_layer(tag) if folder
      created << name
    end
    named << tag

    moved = 0
    skipped = []
    kit.fetch(item, 'ids').each do |id|
      entity = model.find_entity_by_persistent_id(Integer(id))
      owner, copies = entity ? shared_above.call(entity) : nil
      if !entity.is_a?(Sketchup::Group) && !entity.is_a?(Sketchup::ComponentInstance)
        skipped << { id: id, why: entity ? "a #{entity.typename}, not a group or component" : 'no object has this id' }
      elsif only_from && entity.layer.name != only_from
        skipped << { id: id, why: "already on tag #{entity.layer.name}" }
      elsif owner && copies.zero?
        skipped << { id: id, why: "inside #{kit.decode_name(owner.name)}, which is placed nowhere in the model" }
      elsif owner && !shared
        why = "inside #{kit.decode_name(owner.name)}, which has #{copies} copies: pass \"shared\" to change them all"
        skipped << { id: id, why: why }
      else
        entity.layer = tag
        moved += 1
      end
    end
    { tag: name, moved: moved, skipped: skipped }
  end

  scenes = []
  hidden_folder = []
  if @args['visible_in']
    choice = @args['visible_in']
    shows =
      if choice['scenes']
        wanted = choice['scenes'].map do |scene|
          model.pages.find { |page| page.name == scene } || raise(ArgumentError, "no scene named #{scene.inspect}")
        end
        ->(page) { wanted.include?(page) }
      elsif choice['match']
        pattern = Regexp.new(choice['match'])
        ->(page) { pattern =~ page.name ? true : false }
      else
        raise ArgumentError, '"visible_in" takes "match" or "scenes"'
      end
    model.pages.select(&:use_hidden_layers?).each do |page|
      visible = shows.call(page)
      changed = named.uniq.select do |tag|
        was = !(page.layers || []).include?(tag)
        page.set_visibility(tag, visible)
        was != visible
      end
      scenes << { scene: page.name, shows: visible, tags: changed.map(&:name) } unless changed.empty?
      folders = page.respond_to?(:layer_folders) ? (page.layer_folders || []) : []
      if visible && named.any? { |tag| tag.folder && folders.include?(tag.folder) }
        hidden_folder << page.name
      end
    end
  end

  { assignments: results, tags_created: created, scenes_changed: scenes, folder_hidden_in: hidden_folder }
end
