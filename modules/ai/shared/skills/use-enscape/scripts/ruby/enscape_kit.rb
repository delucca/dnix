# frozen_string_literal: true

require 'rexml/document'

module SUBridge
  # Every routine loads this file again. Starting from an empty module lets a changed constant take effect,
  # where assigning it again would only print a warning on each call.
  remove_const(:EnscapeKit) if const_defined?(:EnscapeKit, false)

  # Where Enscape keeps its data in a model, and how the Enscape routines read it. Not a routine: the client skips
  # files whose name ends in kit.rb. Seen on Enscape 4.21 for SketchUp 2026.1, Windows.
  module EnscapeKit
    LIGHT = 'Enscape.Light'
    LIGHT_KEY = 'LightData'
    LIGHT_ROOT = 'SketchupLight'
    MATERIAL = 'Enscape.Material'
    MATERIAL_KEY = 'MaterialData'
    MATERIAL_ROOT = 'SketchupMaterial'
    BOM = "\uFEFF"

    module_function

    def light_definitions(model)
      model.definitions.select { |definition| definition.attribute_dictionary(LIGHT) }
    end

    def light?(entity)
      entity.is_a?(Sketchup::ComponentInstance) && !entity.definition.attribute_dictionary(LIGHT).nil?
    end

    # [material, text] for every material that carries Enscape data.
    def material_data(model)
      found = []
      model.materials.each do |material|
        text = material.get_attribute(MATERIAL, MATERIAL_KEY)
        found << [material, text] if text.is_a?(String)
      end
      found
    end

    # Returns [document, nil], or [nil, why]. One text that does not parse stops Enscape from starting at all.
    def parse(text, root)
      document = REXML::Document.new(text.to_s.sub(/\A#{BOM}/, ''))
      found = document.root ? document.root.name : nil
      return [document, nil] if found == root

      [nil, "the root element is #{found || 'missing'}, not #{root}"]
    rescue REXML::ParseException => e
      [nil, "#{e.message.lines.first.strip} (line #{e.line})"]
    end

    # Child elements as a hash: numbers as numbers, nested blocks as hashes.
    def settings(element)
      element.elements.to_a.each_with_object({}) do |child, found|
        found[child.name] = child.elements.empty? ? scalar(child.text) : settings(child)
      end
    end

    def scalar(text)
      Float(text)
    rescue ArgumentError, TypeError
      text
    end

    # Every place an entity shows: inside a definition with several instances it shows once per instance.
    # Returns [[world transformation, holders from the top down]].
    def placements(entity)
      owner = entity.parent
      return [[entity.transformation, []]] unless owner.is_a?(Sketchup::ComponentDefinition)

      owner.instances.flat_map do |holder|
        placements(holder).map { |world, holders| [world * entity.transformation, holders + [holder]] }
      end
    end
  end
end
