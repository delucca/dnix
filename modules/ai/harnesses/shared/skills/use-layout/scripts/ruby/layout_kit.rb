# frozen_string_literal: true

require 'json'

module SUBridge
  # Routines load this file on every call. Dropping the module first makes each load start clean: no warning for each
  # constant assigned again, and no method or constant left over from an older copy.
  remove_const(:LayoutKit) if const_defined?(:LayoutKit, false)

  # What the LayOut routines share: the item builders, entity signatures and the matcher, the dimension checks and the
  # export. Load it after use-sketchup's kit.rb. The matcher and the checks take plain hashes and arrays, so a test runs
  # them under plain Ruby; everything that touches a Layout object runs only inside SketchUp.
  module LayoutKit
    MATCH_KEYS = %w[kind near_mm frame_mm text color within_mm count].freeze
    MATCH_FILTERS = %w[kind near_mm frame_mm text color].freeze
    MATCH_WITHIN_MM = 0.5
    SEEN_WITHIN_MM = 0.2
    PAPER_NOISE_MM = 0.05
    UNIT_MM = { 'm' => 1000.0, 'cm' => 10.0, 'mm' => 1.0 }.freeze
    OP_KEYS = {
      'remove' => [],
      'move' => %w[by_mm],
      'text' => %w[words font size_pt bold color anchor at_mm],
      'dimension' => %w[text points_mm style],
      'table' => %w[cells size_pt columns_mm rows_mm at_mm],
      'style' => %w[stroke_pt color fill dash]
    }.freeze
    OP_KINDS = {
      'text' => %w[FormattedText], 'dimension' => %w[LinearDimension], 'table' => %w[Table],
      'style' => %w[Path Rectangle Ellipse]
    }.freeze
    CORNERS = %w[top_left top_right bottom_left bottom_right center].freeze
    DIMENSION_STYLE_KEYS = %w[stroke_pt color arrow arrow_size font size_pt text_color bold].freeze
    DEFAULTS = { 'text_pt' => 7.0, 'stroke_pt' => 0.3, 'color' => [40, 40, 40], 'dimension_color' => [200, 40, 40],
                 'units' => 'm', 'precision' => 0.01 }.freeze
    DEFAULT_LAYERS = { 'viewports' => 'Viewports', 'drawing' => 'AI drawing', 'dimensions' => 'AI dimensions',
                       'text' => 'AI text' }.freeze

    module_function

    # ----- plain data -----

    def centre(frame)
      [frame[0] + frame[2] / 2.0, frame[1] + frame[3] / 2.0]
    end

    def close?(first, second, within)
      first.size == second.size && first.zip(second).all? { |a, b| (a.to_f - b.to_f).abs <= within }
    end

    def summary(signature)
      text = signature['text'].to_s.strip
      words = text.empty? ? '' : " #{text[0, 30].inspect}"
      "i=#{signature['i'].inspect} #{signature['kind']} #{signature['frame_mm'].inspect}#{words}"
    end

    def check_criterion(criterion)
      raise ArgumentError, "a match is an object, not #{criterion.inspect}" unless criterion.is_a?(Hash)

      unknown = criterion.keys - MATCH_KEYS
      raise ArgumentError, "unknown match key #{unknown.first.inspect}: use #{MATCH_KEYS.join(', ')}" unless unknown.empty?
      raise ArgumentError, "a match needs one of #{MATCH_FILTERS.join(', ')}" if (criterion.keys & MATCH_FILTERS).empty?
      return if criterion['count'].is_a?(Integer) && criterion['count'].positive?

      raise ArgumentError, 'a match needs "count": how many entities it must find'
    end

    def matches?(signature, criterion)
      within = (criterion['within_mm'] || MATCH_WITHIN_MM).to_f
      frame = signature['frame_mm']
      return false if criterion['kind'] && signature['kind'] != criterion['kind']
      if criterion['near_mm']
        return false unless frame

        x, y = centre(frame)
        return false if Math.hypot(x - criterion['near_mm'][0].to_f, y - criterion['near_mm'][1].to_f) > within
      end
      return false if criterion['frame_mm'] && !(frame && close?(frame, criterion['frame_mm'], within))
      return false if criterion['text'] && !signature['text'].to_s.strip.start_with?(criterion['text'].to_s.strip)
      if criterion['color']
        wanted = criterion['color'].first(3)
        return false unless %w[stroke fill text_color].any? { |key| signature[key] && signature[key].first(3) == wanted }
      end
      true
    end

    # Returns the entities each criterion found, and one problem per criterion that did not find exactly its count.
    def select_all(signatures, criteria, where)
      problems = []
      found = criteria.map do |criterion|
        check_criterion(criterion)
        hits = signatures.select { |signature| matches?(signature, criterion) }
        unless hits.size == criterion['count']
          seen = hits.first(5).map { |hit| summary(hit) }.join('; ')
          problems << "#{where}: #{criterion.reject { |key, _| key == 'count' }.to_json} found #{hits.size}, " \
                      "expected #{criterion['count']}#{seen.empty? ? '' : ": #{seen}"}"
        end
        hits
      end
      [found, problems]
    end

    def seen_problem(signature, seen)
      kind, frame, text = seen.is_a?(Hash) ? seen.values_at('kind', 'frame_mm', 'text') : seen
      return "is #{signature['kind']}, not #{kind}" if kind && signature['kind'] != kind
      if frame && !(signature['frame_mm'] && close?(signature['frame_mm'], frame, SEEN_WITHIN_MM))
        return "has frame #{signature['frame_mm'].inspect}, not #{frame.inspect}"
      end
      return "reads #{signature['text'].to_s.strip.inspect}, not #{text.to_s.strip.inspect}" if text && signature['text'].to_s.strip != text.to_s.strip

      nil
    end

    # The page as layout_inspect printed it: one [kind, frame_mm] pair, or one entity object, per top-level entity.
    def page_seen_problems(signatures, seen, where)
      top = signatures.select { |signature| signature['i'].is_a?(Integer) }
      return ["#{where}: holds #{top.size} entities, \"seen\" lists #{seen.size}"] unless top.size == seen.size

      top.zip(seen).map { |signature, expected| (problem = seen_problem(signature, expected)) && "#{where}: entity #{signature['i']} #{problem}" }.compact
    end

    def op_problems(op, here)
      name = op['op']
      problems = []
      unknown = op.keys - %w[op i seen match] - OP_KEYS[name]
      problems << "#{here}: unknown key #{unknown.first.inspect} for #{name}" unless unknown.empty?
      problems << "#{here}: #{name} needs one of #{OP_KEYS[name].join(', ')}" unless OP_KEYS[name].empty? || (op.keys & OP_KEYS[name]).any?
      case name
      when 'move'
        problems << "#{here}: by_mm is [dx, dy]" unless pair?(op['by_mm'])
      when 'text'
        problems << "#{here}: words cannot be empty: LayOut refuses an empty text" if op.key?('words') && op['words'].to_s.empty?
        problems << "#{here}: anchor is one of #{CORNERS.join(', ')}" if op['anchor'] && !CORNERS.include?(op['anchor'])
        problems << "#{here}: at_mm is [x, y]" if op.key?('at_mm') && !pair?(op['at_mm'])
      when 'dimension'
        problems << "#{here}: text cannot be empty" if op.key?('text') && op['text'].to_s.empty?
        if op.key?('points_mm') && !(op['points_mm'].is_a?(Array) && op['points_mm'].size == 4 && op['points_mm'].all? { |point| pair?(point) })
          problems << "#{here}: points_mm is four [x, y]: start and end connection points, then start and end extent points"
        end
        unknown_style = (op['style'] || {}).keys - DIMENSION_STYLE_KEYS
        problems << "#{here}: unknown style key #{unknown_style.first.inspect}" unless unknown_style.empty?
      when 'table'
        (op['cells'] || []).each do |cell|
          unless cell.is_a?(Array) && cell.size == 3 && cell[0].is_a?(Integer) && cell[1].is_a?(Integer) && !cell[2].to_s.empty?
            problems << "#{here}: a cell is [row, column, \"words\"], counted from 0, with words that are not empty"
          end
        end
        problems << "#{here}: at_mm is [x, y]" if op.key?('at_mm') && !pair?(op['at_mm'])
      end
      problems
    end

    def table_problems(op, signature, here)
      return [] unless op['op'] == 'table' && signature['rows']

      problems = []
      rows = signature['rows']
      columns = signature['columns']
      (op['cells'] || []).each do |row, column, _|
        problems << "#{here}: cell [#{row}, #{column}] is outside a table of #{rows} x #{columns}" unless row.to_i.between?(0, rows - 1) && column.to_i.between?(0, columns - 1)
      end
      problems << "#{here}: columns_mm has #{op['columns_mm'].size} widths, the table has #{columns} columns" if op['columns_mm'] && op['columns_mm'].size != columns
      problems << "#{here}: rows_mm has #{op['rows_mm'].size} heights, the table has #{rows} rows" if op['rows_mm'] && op['rows_mm'].size != rows
      problems
    end

    # Resolves every op of one page to the addresses it touches and lists every problem, before anything changes.
    def plan_ops(signatures, ops, where)
      problems = []
      by_address = {}
      signatures.each { |signature| by_address[signature['i']] = signature }
      resolved = []
      ops.each_with_index do |op, n|
        here = "#{where}, op #{n + 1} (#{op['op']})"
        unless OP_KEYS.key?(op['op'])
          problems << "#{here}: unknown op, use #{OP_KEYS.keys.join(', ')}"
          next
        end
        problems.concat(op_problems(op, here))
        targets =
          if op.key?('i')
            signature = by_address[op['i']]
            seen = op['seen']
            if signature.nil?
              problems << "#{here}: no entity at i=#{op['i'].inspect}"
              []
            elsif !(seen.is_a?(Hash) && seen['kind'] && seen['frame_mm'])
              problems << "#{here}: an op by \"i\" needs \"seen\" with the kind and frame_mm layout_inspect printed"
              []
            elsif (problem = seen_problem(signature, seen))
              problems << "#{here}: entity #{op['i'].inspect} #{problem}"
              []
            else
              [signature]
            end
          elsif op.key?('match')
            begin
              hits, more = select_all(signatures, [op['match']], here)
              problems.concat(more)
              hits.first
            rescue ArgumentError => e
              problems << "#{here}: #{e.message}"
              []
            end
          else
            problems << "#{here}: address the entity by \"i\" with \"seen\", or by \"match\" with a count"
            []
          end
        allowed = OP_KINDS[op['op']]
        targets.each do |target|
          problems << "#{here}: #{op['op']} does not apply to #{target['kind']} at i=#{target['i'].inspect}" if allowed && !allowed.include?(target['kind'])
          problems.concat(table_problems(op, target, here))
        end
        resolved << { 'op' => op, 'targets' => targets.map { |target| target['i'] } }
      end
      removed = resolved.select { |entry| entry['op']['op'] == 'remove' }.flat_map { |entry| entry['targets'] }
      changed = resolved.reject { |entry| entry['op']['op'] == 'remove' }.flat_map { |entry| entry['targets'] }
      (removed & changed).uniq.each { |address| problems << "#{where}: entity #{address.inspect} is both removed and changed" }
      [resolved, problems]
    end

    def pair?(value)
      value.is_a?(Array) && value.size == 2 && value.all? { |number| number.is_a?(Numeric) }
    end

    # points: start and end connection points, then start and end extent points, in paper mm. The extent points carry
    # the measured direction.
    def paper_length(points)
      a, b = points[2], points[3]
      Math.hypot(b[0] - a[0], b[1] - a[1])
    end

    # scale is paper over model, as LayOut stores it: 0.02 at 1:50.
    def measured_mm(points, scale)
      return nil unless scale.to_f.positive?

      paper_length(points) / scale.to_f
    end

    def number_in(text)
      found = text.to_s[/-?\d+(?:[.,]\d+)?/]
      return nil unless found

      [found.tr(',', '.').to_f, found[/[.,](\d+)\z/, 1].to_s.size]
    end

    # True when the number in the text is the measured length in none of m, cm and mm, at the text's precision with
    # 1 mm to spare; nil when the text holds no number.
    def disagrees?(text, length_mm)
      found = number_in(text)
      return nil unless found && length_mm

      value, decimals = found
      UNIT_MM.values.none? { |per| (value - length_mm / per).abs <= 0.5 * 10.0**-decimals + 1.0 / per }
    end

    # before and after map an address to { 'text', 'points', 'scale' }. Lists each dimension not in skip whose text,
    # scale or paper length moved.
    def dimension_changes(before, after, skip = [])
      before.each_with_object([]) do |(address, was), changes|
        next if skip.include?(address)

        now = after[address]
        if now.nil?
          changes << { 'i' => address, 'text' => was['text'], 'gone' => true }
          next
        end
        text_moved = now['text'].to_s != was['text'].to_s
        scale_moved = (now['scale'].to_f - was['scale'].to_f).abs > 1e-6
        length_moved = (paper_length(now['points']) - paper_length(was['points'])).abs > PAPER_NOISE_MM
        next unless text_moved || scale_moved || length_moved

        lengths = [was, now].map { |entry| (length = measured_mm(entry['points'], entry['scale'])) && length.round(1) }
        changes << { 'i' => address, 'text' => [was['text'], now['text']], 'scale' => [was['scale'], now['scale']],
                     'length_mm' => lengths }
      end
    end

    # A scene camera's target lands on the frame centre, so a model point keeps its offset from the centre whatever the
    # frame's size. Returns a frame centred where the anchor puts the drawing and large enough to hold the clip.
    def anchor_frame(clip_mm, offset_mm, at_mm, margin_mm = 5.0)
      cx = at_mm[0] - offset_mm[0]
      cy = at_mm[1] - offset_mm[1]
      x, y, width, height = clip_mm
      half_width = [(x - cx).abs, (x + width - cx).abs].max + margin_mm
      half_height = [(y - cy).abs, (y + height - cy).abs].max + margin_mm
      [cx - half_width, cy - half_height, half_width * 2, half_height * 2]
    end

    def clip_outside?(frame_mm, clip_mm)
      fx, fy, fw, fh = frame_mm
      x, y, width, height = clip_mm
      x < fx - 0.01 || y < fy - 0.01 || x + width > fx + fw + 0.01 || y + height > fy + fh + 0.01
    end

    # values: [m11, m12, m21, m22, tx, ty], page x' = m11 x + m12 y + tx and y' = m21 x + m22 y + ty, page y growing
    # down. The rotation is clockwise on the sheet; a mirrored entity is read as flipped left to right, then turned.
    def turn(values)
      m11, m12, m21, m22 = values.map(&:to_f)
      mirrored = m11 * m22 - m12 * m21 < 0
      angle = mirrored ? Math.atan2(-m21, -m11) : Math.atan2(m21, m11)
      degrees = (angle * 180 / Math::PI).round(1) % 360
      { 'rotation' => degrees.zero? ? 0.0 : degrees, 'mirrored' => mirrored }
    end

    def with_decimal_mark(text, mark)
      raise ArgumentError, "decimal_mark is \",\" or \".\", not #{mark.inspect}" unless [',', '.'].include?(mark)

      other = mark == ',' ? '.' : ','
      text.gsub(/(\d)#{Regexp.escape(other)}(\d)/) { "#{Regexp.last_match(1)}#{mark}#{Regexp.last_match(2)}" }
    end

    # The layers the routines write on, by role: the caller's names in defaults.layers over the defaults.
    def layer_names(defaults)
      given = (defaults || {})['layers'] || {}
      raise ArgumentError, "defaults.layers is an object with any of #{DEFAULT_LAYERS.keys.join(', ')}" unless given.is_a?(Hash)

      unknown = given.keys - DEFAULT_LAYERS.keys
      raise ArgumentError, "unknown key #{unknown.first.inspect} in defaults.layers: use #{DEFAULT_LAYERS.keys.join(', ')}" unless unknown.empty?

      blank = given.keys.select { |role| given[role].to_s.strip.empty? }
      raise ArgumentError, "defaults.layers.#{blank.first} names no layer" unless blank.empty?

      DEFAULT_LAYERS.merge(given)
    end

    # The standard layers are made only when a page adds items without naming a layer of its own.
    def standard_layers_needed?(specs)
      specs.any? { |spec| spec['add'] && !spec['layer'] }
    end

    # What would stop an export, checked before a build spends minutes.
    def export_problems(spec)
      return [] unless spec

      problems = []
      problems << 'export needs "pdf", "png_folder" or both' unless spec['pdf'] || spec['png_folder']
      problems << "#{spec['pdf']} already exists: choose another name, a file is never replaced" if spec['pdf'] && File.exist?(spec['pdf'])
      folder = spec['png_folder']
      if folder && File.exist?(folder) && !(File.directory?(folder) && Dir.empty?(folder))
        problems << "#{folder} already holds files: choose a new folder, files are never replaced"
      end
      problems << "quality is low, medium or high, not #{spec['quality'].inspect}" if spec['quality'] && !%w[low medium high].include?(spec['quality'])
      problems
    end

    # "1,3-5" or [1, 3, 4, 5] to page numbers counted from 1.
    def page_numbers(spec, count)
      numbers =
        if spec.is_a?(Array)
          spec.map { |value| Integer(value) }
        else
          spec.to_s.split(',').flat_map do |part|
            first, last = part.strip.split('-', 2).map { |value| Integer(value) }
            last ? (first..last).to_a : [first]
          end
        end
      bad = numbers.reject { |number| number.between?(1, count) }
      raise ArgumentError, "the document has #{count} pages, not #{bad.first}" unless bad.empty?

      numbers.uniq
    end

    # ----- inside SketchUp -----

    def items(collection)
      found = []
      collection.each { |item| found << item }
      found
    end

    def kind(entity)
      entity.class.name.split('::').last
    end

    def rgb(color)
      color && [color.red, color.green, color.blue]
    end

    def frame_of(entity)
      SUBridge::Kit.frame_mm(entity.bounds)
    rescue StandardError
      nil
    end

    # Every entity of a collection with its address: i for a top-level entity, [i, j] for a member of a group.
    def entries(collection)
      list = []
      i = 0
      collection.each do |entity|
        list << [i, entity]
        if entity.is_a?(Layout::Group)
          j = 0
          entity.entities.each do |member|
            list << [[i, j], member]
            j += 1
          end
        end
        i += 1
      end
      list
    end

    def signature(entity, address)
      found = { 'i' => address, 'kind' => kind(entity), 'frame_mm' => frame_of(entity) }
      case entity
      when Layout::FormattedText
        found['text'] = entity.plain_text.to_s
        found['text_color'] = rgb(entity.style.text_color)
      when Layout::LinearDimension
        found['text'] = entity.text.display_text.to_s
      when Layout::Table
        found['rows'], found['columns'] = entity.dimensions
      when Layout::Path, Layout::Rectangle, Layout::Ellipse
        style = entity.style
        found['stroke'] = rgb(style.stroke_color) unless style.stroked == false
        found['fill'] = rgb(style.fill_color) if style.solid_filled
      end
      found
    end

    def paper_points(dimension)
      [dimension.start_connection_point, dimension.end_connection_point, dimension.start_extent_point,
       dimension.end_extent_point].map { |point| [point.x.to_f * Kit::MM_PER_INCH, point.y.to_f * Kit::MM_PER_INCH] }
    end

    def dimension_state(dimension)
      { 'text' => dimension.text.display_text.to_s, 'points' => paper_points(dimension), 'scale' => dimension.scale }
    end

    def layer_of(entity)
      instance = entity.layer_instance
      instance ||= entity.group && entity.group.layer_instance
      instance && instance.definition
    end

    # Exports a document already in memory. The PNG pages print the paper colour; the file on disk keeps its setting.
    def export(document, spec)
      raise 'export needs "pdf", "png_folder" or both' unless spec['pdf'] || spec['png_folder']

      qualities = { 'low' => Layout::PageInfo::RESOLUTION_LOW, 'medium' => Layout::PageInfo::RESOLUTION_MEDIUM,
                    'high' => Layout::PageInfo::RESOLUTION_HIGH }
      quality = spec['quality'] || 'high'
      document.page_info.output_resolution = qualities.fetch(quality) { raise "unknown quality #{quality.inspect}" }
      options = {}
      options[:page_range] = spec['pages'].to_s if spec['pages']
      result = {}
      if spec['pdf']
        pdf = Kit.new_file(spec['pdf'])
        document.export(pdf, options)
        result[:pdf] = pdf
      end
      if spec['png_folder']
        folder = Kit.new_folder(spec['png_folder'])
        # Paper that is not printed exports as transparent, which most viewers show as black.
        document.page_info.print_paper_color = true
        document.export(File.join(folder, 'page.png'), options.merge(dpi: (spec['dpi'] || 110).to_i))
        result[:png] = Dir.children(folder).sort.map { |name| File.join(folder, name) }
      end
      result
    end

    # Adds the items of one page spec: viewports, images, tables, shapes, dimensions, labels and texts, in that order.
    class Builder
      attr_reader :viewports

      def initialize(document, defaults = {})
        @document = document
        @kit = SUBridge::Kit
        @defaults = DEFAULTS.merge(defaults || {})
        @names = LayoutKit.layer_names(defaults)
        @layers = {}
        @viewports = {}
        @scales = {}
      end

      def layer(name, shared = false)
        @layers[name] ||= LayoutKit.items(@document.layers).find { |candidate| candidate.name == name } ||
                          @document.layers.add(name, shared)
      end

      def standard_layers
        DEFAULT_LAYERS.keys.map { |role| layer(@names[role]) }
      end

      # One page spec. With fixed_layer every item goes on that layer; a nil page puts them on a shared layer.
      def add(page, spec, skp: nil, template: false, fixed_layer: nil)
        @page = page
        @fixed_layer = fixed_layer
        @viewports = {}
        @scales = {}
        frames = (spec['viewports'] || []).map { |item| viewport(item, skp.respond_to?(:call) ? skp.call : skp, template) }
        (spec['images'] || []).each { |item| image(item) }
        # Tables go under the shapes, so a symbol drawn in a cell stays visible.
        (spec['tables'] || []).each { |item| table(item) }
        (spec['shapes'] || []).each { |item| shape(item) }
        values = (spec['dimensions'] || []).map { |item| dimension(item) }
        (spec['labels'] || []).each { |item| label(item) }
        (spec['texts'] || []).each do |item|
          item = item.merge('at' => item['at_mm']) if item['at_mm'] && !item['at']
          text(item)
        end
        { viewports: frames, dimensions: values }
      end

      # role: viewports, drawing, dimensions or text.
      def place(entity, role)
        target = @fixed_layer || layer(@names.fetch(role))
        @page ? @document.add_entity(entity, target, @page) : @document.add_entity(entity, target)
        entity
      end

      def colour(values)
        Sketchup::Color.new(*values)
      end

      def paper(x_mm, y_mm)
        Geom::Point2d.new(@kit.inches(x_mm), @kit.inches(y_mm))
      end

      # A point in page millimetres, from a page point or from a model point seen through a viewport of this page.
      def locate(point, item)
        return [point[0].to_f, point[1].to_f] if point.size == 2

        name = item['viewport']
        viewport = @viewports[name]
        raise "a model point needs \"viewport\"; this page has #{@viewports.keys.inspect}, not #{name.inspect}" unless viewport

        placed = viewport.model_to_paper_point(@kit.point3d(point))
        [placed.x * Kit::MM_PER_INCH, placed.y * Kit::MM_PER_INCH]
      end

      def stroke(style, item)
        style.stroked = true
        style.stroke_width = (item['stroke_pt'] || @defaults['stroke_pt']).to_f
        style.stroke_color = colour(item['color'] || @defaults['color'])
        style.stroke_pattern = LayoutKit.dash(item['dash']) if item['dash']
        style.solid_filled = !item['fill'].nil?
        style.fill_color = colour(item['fill']) if item['fill']
        style
      end

      def write(style, item)
        style.font_size = (item['size_pt'] || @defaults['text_pt']).to_f
        family = item['font'] || @defaults['font']
        style.font_family = family if family
        style.text_color = colour(item['color'] || @defaults['color'])
        style.text_bold = true if item['bold']
        style.text_italic = true if item['italic']
        style
      end

      def text(item)
        x, y = locate(@kit.fetch(item, 'at'), item)
        shift = item['offset_mm'] || [0, 0]
        point = paper(x + shift[0], y + shift[1])
        words = Layout::FormattedText.new(@kit.fetch(item, 'text').to_s, point, LayoutKit.anchor(item['anchor'] || 'top_left'))
        place(words, 'text')
        # add_entity resets a style set before it, so the style goes on afterwards.
        words.style = write(words.style, item)
        words.transform!(Geom::Transformation2d.rotation(point, item['rotate'].to_f * Math::PI / 180)) if item['rotate']
        words
      end

      def shape(item)
        kind = item['kind'] || 'line'
        entity =
          case kind
          when 'rect'
            Layout::Rectangle.new(@kit.frame(@kit.fetch(item, 'frame_mm')))
          when 'circle'
            x, y = locate(@kit.fetch(item, 'center'), item)
            radius = @kit.fetch(item, 'radius_mm').to_f
            Layout::Ellipse.new(@kit.frame([x - radius, y - radius, radius * 2, radius * 2]))
          when 'line', 'polygon'
            points = @kit.fetch(item, 'points').map { |point| paper(*locate(point, item)) }
            raise "a #{kind} needs at least two points" if points.size < 2

            path = Layout::Path.new(points[0], points[1])
            points.drop(2).each { |point| path.append_point(point) }
            path.close if kind == 'polygon'
            path
          else
            raise "unknown shape kind #{kind.inspect}"
          end
        place(entity, 'drawing')
        entity.style = stroke(entity.style, item)
        entity
      end

      def dimension(item)
        ax, ay = locate(@kit.fetch(item, 'from'), item)
        bx, by = locate(@kit.fetch(item, 'to'), item)
        length = Math.hypot(bx - ax, by - ay)
        raise "a dimension from #{item['from'].inspect} to #{item['to'].inspect} has no length on the page" if length < 0.01

        # LayOut puts a positive height on this side of the direction of travel.
        normal = [(by - ay) / length, -(bx - ax) / length]
        height =
          if item['at']
            qx, qy = locate(item['at'], item)
            (qx - ax) * normal[0] + (qy - ay) * normal[1]
          else
            (item['offset_mm'] || 8).to_f
          end
        dimension = Layout::LinearDimension.new(paper(ax, ay), paper(bx, by), @kit.inches(height))
        place(dimension, 'dimensions')
        scale = item['scale'] || @scales[item['viewport']]
        if scale
          dimension.auto_scale = false
          dimension.scale = 1.0 / scale.to_f
        end
        gap = @kit.inches((item['gap_mm'] || 1.0).to_f)
        dimension.start_offset_length = gap
        dimension.end_offset_length = gap
        style = dimension.style
        unit = item['units'] || @defaults['units']
        style.set_dimension_units(LayoutKit.units(unit), (item['precision'] || @defaults['precision']).to_f)
        style.suppress_dimension_units = true
        style.dimension_vertical_alignment = Layout::Style::DIMENSION_TEXT_ABOVE
        LayoutKit.dimension_lines(style, 'stroke_pt' => item['stroke_pt'] || @defaults['stroke_pt'],
                                         'color' => item['color'] || @defaults['dimension_color'],
                                         'arrow' => 'slash', 'arrow_size' => 1.5)
        style.set_sub_style(Layout::Style::DIMENSION_TEXT, write(style.get_sub_style(Layout::Style::DIMENSION_TEXT), item.reject { |key, _| key == 'color' }))
        dimension.style = style
        words = item['text']
        mark = item['decimal_mark'] || @defaults['decimal_mark']
        if words.nil? && mark
          shown = dimension.text.display_text.to_s
          marked = LayoutKit.with_decimal_mark(shown, mark)
          words = marked unless marked == shown
        end
        if words
          LayoutKit.replace_words(dimension, words.to_s) { |style_of_words| write(style_of_words, item.reject { |key, _| key == 'color' }) }
          dimension.leader_line_type = Layout::LinearDimension::LEADER_LINE_TYPE_HIDDEN
        end
        dimension.text.display_text
      end

      # A callout: a dot on the target, a leader to the text and a shelf under its first line.
      def label(item)
        tx, ty = locate(@kit.fetch(item, 'target'), item)
        shift = item['offset_mm'] || [12, -8]
        ax = tx + shift[0]
        ay = ty + shift[1]
        left = (item['side'] || (shift[0].negative? ? 'left' : 'right')) == 'left'
        note = { 'text' => @kit.fetch(item, 'text'), 'at' => [ax + (left ? -0.6 : 0.6), ay - 0.4],
                 'anchor' => left ? 'bottom_right' : 'bottom_left' }.merge(item.slice('size_pt', 'font', 'bold', 'italic'))
        note['color'] = item['text_color'] if item['text_color']
        words = text(note)
        shelf = words.bounds.width * Kit::MM_PER_INCH + 1.2
        leader = Layout::Path.new(paper(tx, ty), paper(ax, ay))
        leader.append_point(paper(ax + (left ? -shelf : shelf), ay))
        place(leader, 'drawing')
        style = stroke(leader.style, item.reject { |key, _| key == 'fill' })
        style.solid_filled = false
        style.start_arrow_type = Layout::Style::ARROW_FILLED_CIRCLE
        style.start_arrow_size = 0.7
        leader.style = style
      end

      def table(item)
        rows = @kit.fetch(item, 'rows')
        widths = @kit.fetch(item, 'columns_mm')
        heights = item['row_mm'].is_a?(Array) ? item['row_mm'] : Array.new(rows.size, (item['row_mm'] || 5).to_f)
        raise "the table has #{rows.size} rows and #{heights.size} row heights" unless heights.size == rows.size

        x, y = @kit.fetch(item, 'at_mm')
        table = Layout::Table.new(@kit.frame([x, y, widths.sum, heights.sum]), rows.size, widths.size)
        place(table, 'drawing')
        header = (item['header_rows'] || 1).to_i
        rows.each_with_index do |row, row_index|
          raise "row #{row_index + 1} has #{row.size} cells, the table has #{widths.size} columns" unless row.size == widths.size

          row.each_with_index do |value, column_index|
            next if value.to_s.empty?

            words = Layout::FormattedText.new(value.to_s, Geom::Point2d.new(0, 0), Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)
            words.apply_style(write(words.style, item.merge('bold' => row_index < header)))
            table[row_index, column_index].data = words
          end
        end
        edge = lambda do |style|
          style.stroke_width = (item['stroke_pt'] || @defaults['stroke_pt']).to_f
          style.stroke_color = colour(item['line_color'] || @defaults['color'])
          style
        end
        widths.each_with_index do |width_mm, index|
          column = table.get_column(index)
          column.width = @kit.inches(width_mm)
          column.left_edge_style = edge.call(column.left_edge_style)
          column.right_edge_style = edge.call(column.right_edge_style)
        end
        heights.each_with_index do |height_mm, index|
          row = table.get_row(index)
          row.height = @kit.inches(height_mm)
          row.top_edge_style = edge.call(row.top_edge_style)
          row.bottom_edge_style = edge.call(row.bottom_edge_style)
        end
        table
      end

      def image(item)
        path = @kit.fetch(item, 'path')
        raise "no image at #{path}" unless File.file?(path)

        place(Layout::Image.new(path, @kit.frame(@kit.fetch(item, 'frame_mm'))), 'drawing')
      end

      def viewport(item, skp, template)
        scene = @kit.fetch(item, 'scene')
        anchor = item['anchor']
        clip = item['clip_mm']
        frame_mm = item['frame_mm']
        if frame_mm.nil?
          unless anchor && clip && item['scale']
            raise "the viewport of #{scene.inspect} needs \"frame_mm\", or \"anchor\" with \"clip_mm\" and \"scale\""
          end

          probe = framed(item, skp, clip, template)
          offset = landing(probe, anchor).zip(LayoutKit.centre(@kit.frame_mm(probe.bounds))).map { |a, b| a - b }
          @document.remove_entity(probe)
          frame_mm = LayoutKit.anchor_frame(clip, offset, @kit.fetch(anchor, 'at_mm'))
        end
        viewport = framed(item, skp, frame_mm, template)
        if anchor
          now = landing(viewport, anchor)
          wanted = @kit.fetch(anchor, 'at_mm')
          viewport.transform!(Geom::Transformation2d.translation(Geom::Vector2d.new(@kit.inches(wanted[0] - now[0]), @kit.inches(wanted[1] - now[1]))))
          moved = @kit.frame_mm(viewport.bounds)
          if clip && LayoutKit.clip_outside?(moved, clip)
            raise "anchoring #{scene.inspect} moved its frame to #{moved.inspect}, which leaves part of clip_mm " \
                  "#{clip.inspect} outside it and the drawing would come out cut: leave out frame_mm and the routine " \
                  'sizes the frame itself'
          end
        end
        viewport.clip_mask = Layout::Rectangle.new(@kit.frame(clip)) if clip
        viewport.render if viewport.render_needed?
        if item['id']
          @viewports[item['id']] = viewport
          @scales[item['id']] = item['scale']
        end
        if item['title']
          label = item['scale'] ? "#{item['title']}\n1:#{item['scale']}" : item['title']
          under = item['frame_mm'] || clip
          text('text' => label, 'at' => [under[0], under[1] + under[3] + 3], 'size_pt' => 12)
        end
        { scene: scene, scale: item['scale'], frame_mm: @kit.frame_mm(viewport.bounds) }
      end

      # Where the anchor's model point lands, in page mm. model_to_paper_point answers from the last render: after a
      # view or scale change it still maps the old camera.
      def landing(viewport, anchor)
        viewport.render if viewport.render_needed?
        point = viewport.model_to_paper_point(@kit.point3d(@kit.fetch(anchor, 'model')))
        [point.x * Kit::MM_PER_INCH, point.y * Kit::MM_PER_INCH]
      end

      def framed(item, skp, frame_mm, template)
        turns = { 0 => 0, 90 => 1, 180 => 2, 270 => 3 }.fetch((item['rotate'] || 0).to_i) do
          raise "rotate must be 0, 90, 180 or 270, not #{item['rotate'].inspect}"
        end
        centre_mm = LayoutKit.centre(frame_mm)
        centre = paper(*centre_mm)
        # A quarter turn swaps width and height, so the viewport starts with them swapped around the same centre.
        placed_mm = turns.odd? ? [centre_mm[0] - frame_mm[3] / 2.0, centre_mm[1] - frame_mm[2] / 2.0, frame_mm[3], frame_mm[2]] : frame_mm
        viewport = Layout::SketchUpModel.new(skp, @kit.frame(placed_mm))
        place(viewport, 'viewports')
        scene = @kit.fetch(item, 'scene')
        scene_index = viewport.scenes.index(scene)
        unless scene_index
          # add_entity links the viewport to the copy of the model the template already stores for this path.
          if template
            raise "no scene named #{scene.inspect} in #{File.basename(skp)} as the template stores it: save the model " \
                  'after creating scenes; when it is saved, the template keeps an older copy, so open the template in ' \
                  'LayOut, update that reference (File > Document Setup > References) and save it, or build without the template'
          end

          raise "the model file has no scene named #{scene.inspect}: save the model after creating scenes"
        end

        viewport.current_scene = scene_index
        viewport.view = LayoutKit.standard_view(item['view']) if item['view']
        if item['scale']
          viewport.perspective = false
          viewport.scale = 1.0 / item['scale'].to_f
          viewport.preserve_scale_on_resize = true
        end
        viewport.render_mode = LayoutKit.render_mode(item['render'] || 'vector')
        viewport.display_background = false if item['background'] == false
        # Mirror before turning, so a mirrored ceiling plan lands in the orientation of the plan turned the same way.
        viewport.transform!(Geom::Transformation2d.scaling(centre, -1.0, 1.0)) if item['mirror']
        viewport.transform!(Geom::Transformation2d.rotation(centre, turns * Math::PI / 2)) unless turns.zero?
        viewport
      end
    end

    def render_mode(name)
      { 'vector' => Layout::SketchUpModel::VECTOR_RENDER, 'hybrid' => Layout::SketchUpModel::HYBRID_RENDER,
        'raster' => Layout::SketchUpModel::RASTER_RENDER }.fetch(name) { raise "unknown render mode #{name.inspect}" }
    end

    def render_name(mode)
      { Layout::SketchUpModel::VECTOR_RENDER => 'vector', Layout::SketchUpModel::HYBRID_RENDER => 'hybrid',
        Layout::SketchUpModel::RASTER_RENDER => 'raster' }[mode]
    end

    def standard_view(name)
      { 'top' => Layout::SketchUpModel::TOP_VIEW, 'bottom' => Layout::SketchUpModel::BOTTOM_VIEW,
        'front' => Layout::SketchUpModel::FRONT_VIEW, 'back' => Layout::SketchUpModel::BACK_VIEW,
        'left' => Layout::SketchUpModel::LEFT_VIEW, 'right' => Layout::SketchUpModel::RIGHT_VIEW,
        'iso' => Layout::SketchUpModel::ISO_VIEW }.fetch(name) { raise "unknown view #{name.inspect}" }
    end

    def units(name)
      { 'm' => Layout::Style::DECIMAL_METERS, 'cm' => Layout::Style::DECIMAL_CENTIMETERS,
        'mm' => Layout::Style::DECIMAL_MILLIMETERS }.fetch(name) { raise "unknown units #{name.inspect}" }
    end

    def dash(name)
      { 'solid' => Layout::Style::STROKE_PATTERN_SOLID, 'dash' => Layout::Style::STROKE_PATTERN_DASH,
        'dot' => Layout::Style::STROKE_PATTERN_DOT, 'dash_dot' => Layout::Style::STROKE_PATTERN_DASH_DOT,
        'short_dash' => Layout::Style::STROKE_PATTERN_SHORT_DASH }.fetch(name) { raise "unknown dash #{name.inspect}" }
    end

    def arrow(name)
      { 'none' => Layout::Style::ARROW_NONE, 'slash' => Layout::Style::ARROW_SLASH_RIGHT,
        'slash_left' => Layout::Style::ARROW_SLASH_LEFT, 'dot' => Layout::Style::ARROW_FILLED_CIRCLE,
        'triangle' => Layout::Style::ARROW_FILLED_TRIANGLE, 'overrun' => Layout::Style::ARROW_OVERRUN,
        't' => Layout::Style::ARROW_T }.fetch(name) { raise "unknown arrow #{name.inspect}" }
    end

    def anchor(name)
      { 'top_left' => Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT, 'top_center' => Layout::FormattedText::ANCHOR_TYPE_TOP_CENTER,
        'top_right' => Layout::FormattedText::ANCHOR_TYPE_TOP_RIGHT, 'center_left' => Layout::FormattedText::ANCHOR_TYPE_CENTER_LEFT,
        'center' => Layout::FormattedText::ANCHOR_TYPE_CENTER_CENTER, 'center_right' => Layout::FormattedText::ANCHOR_TYPE_CENTER_RIGHT,
        'bottom_left' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_LEFT, 'bottom_center' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_CENTER,
        'bottom_right' => Layout::FormattedText::ANCHOR_TYPE_BOTTOM_RIGHT }.fetch(name) { raise "unknown anchor #{name.inspect}" }
    end

    # Stroke, arrows and colour of a dimension live in sub-styles; set on the style itself they change nothing.
    def dimension_lines(style, item)
      parts = [Layout::Style::DIMENSION_LINE, Layout::Style::DIMENSION_START_EXTENSION_LINE,
               Layout::Style::DIMENSION_END_EXTENSION_LINE, Layout::Style::DIMENSION_LEADER_LINE]
      parts.each do |part|
        sub = style.get_sub_style(part)
        sub.stroke_width = item['stroke_pt'].to_f if item['stroke_pt']
        sub.stroke_color = Sketchup::Color.new(*item['color']) if item['color']
        if part == Layout::Style::DIMENSION_LINE
          if item['arrow']
            sub.start_arrow_type = arrow(item['arrow'])
            sub.end_arrow_type = arrow(item['arrow'])
          end
          if item['arrow_size']
            sub.start_arrow_size = item['arrow_size'].to_f
            sub.end_arrow_size = item['arrow_size'].to_f
          end
        end
        style.set_sub_style(part, sub)
      end
      style
    end

    # New words on a dimension keep the text LayOut placed: a new FormattedText would keep its own position and get a
    # leader. Replacing the words resets their style, so the block restyles them afterwards.
    def replace_words(dimension, words)
      text = dimension.text
      style = text.style
      text.plain_text = words
      text.apply_style(block_given? ? yield(style) : style)
      dimension.custom_text = true
      dimension.text = text
    end
  end
end
