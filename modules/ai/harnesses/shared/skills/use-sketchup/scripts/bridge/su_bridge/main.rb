# frozen_string_literal: true

require 'json'
require 'securerandom'
require 'socket'
require 'sketchup'

module SUBridge
  VERSION = '0.1.2'
  HOST = '127.0.0.1'
  # Other SketchUp bridges default to 9876. A busy port falls back to one the system picks.
  DEFAULT_PORT = 9877
  STATE_PATH = File.join(Dir.home, '.sketchup-bridge.json')
  PREFERENCES = 'SUBridge'
  # Ten polls a second keep a call's wait under a tenth of a second without loading an idle SketchUp.
  TICK_SECONDS = 0.1
  # A local client sends its one line at once; a connection silent this long is not a client.
  IDLE_SECONDS = 10.0
  WRITE_SECONDS = 10.0
  # The state file has vanished while the bridge kept running; only a missing file is written again, so two
  # SketchUp instances never take it from each other.
  STATE_CHECK_SECONDS = 5.0
  # Requests carry code and arguments, never file contents: files travel as paths.
  REQUEST_LIMIT = 4 * 1024 * 1024

  class Refused < StandardError; end

  class QuitObserver < Sketchup::AppObserver
    def onQuit
      SUBridge.stop
    end
  end

  class << self
    def running?
      !@server.nil?
    end

    def start
      return write_state if running? && !own_state?
      return if running?

      @token = SecureRandom.hex(24)
      @server = listen
      @timer = UI.start_timer(TICK_SECONDS, true) { tick }
      write_state
    end

    def stop
      UI.stop_timer(@timer) if @timer
      drop_client
      @server.close if @server
      @server = @timer = @token = @state_checked = nil
      File.delete(STATE_PATH) if own_state?
    end

    def summary
      return 'Automation Bridge is stopped. Extensions > Automation Bridge > Start runs it again.' unless running?

      "Automation Bridge is running. Nothing else to do.\n\nIt listens on #{HOST}:#{@server.addr[1]}; " \
        "its token is in #{STATE_PATH}."
    end

    private

    def listen
      TCPServer.new(HOST, DEFAULT_PORT)
    rescue Errno::EADDRINUSE, Errno::EACCES
      TCPServer.new(HOST, 0)
    end

    def write_state
      state = { port: @server.addr[1], token: @token, pid: Process.pid, sketchup: Sketchup.version, bridge: VERSION }
      File.write(STATE_PATH, JSON.generate(state), perm: 0o600)
      File.chmod(0o600, STATE_PATH)
      @state_checked = Time.now
    end

    def restore_state
      return if @state_checked && Time.now - @state_checked < STATE_CHECK_SECONDS

      @state_checked = Time.now
      write_state unless File.exist?(STATE_PATH)
    end

    def own_state?
      File.exist?(STATE_PATH) && JSON.parse(File.read(STATE_PATH))['pid'] == Process.pid
    rescue StandardError
      false
    end

    # A routine that opens a dialog runs a nested event loop, and the timer fires again inside it.
    def tick
      return if @busy || !running?

      @busy = true
      begin
        restore_state
        @client ? serve : accept
      rescue StandardError => e
        drop_client
        warn "SUBridge: #{e.class}: #{e.message}"
      ensure
        @busy = false
      end
    end

    def accept
      socket = @server.accept_nonblock(exception: false)
      return if socket == :wait_readable

      @client = socket
      @buffer = String.new
      @deadline = Time.now + IDLE_SECONDS
    end

    def serve
      chunk = @client.read_nonblock(65_536, exception: false)
      if chunk == :wait_readable
        drop_client if Time.now > @deadline
        return
      end
      return drop_client if chunk.nil?

      @buffer << chunk
      newline = @buffer.index("\n")
      if newline.nil? && @buffer.bytesize > REQUEST_LIMIT
        reply(id: nil, ok: false, error: "request exceeds #{REQUEST_LIMIT} bytes")
        return drop_client
      end
      return unless newline

      reply(answer(@buffer[0, newline]))
      drop_client
      # What a request leaves behind can be a LayOut document of hundreds of megabytes behind a wrapper of a few
      # bytes, which gives the collector no reason to run: unreleased, they pile up until SketchUp dies.
      GC.start
    end

    def drop_client
      @client.close if @client && !@client.closed?
      @client = @buffer = @deadline = nil
    end

    def answer(line)
      request = JSON.parse(line.force_encoding(Encoding::UTF_8))
      raise Refused, 'the request is not a JSON object' unless request.is_a?(Hash)

      id = request['id']
      raise Refused, 'wrong or missing token' unless token?(request['token'])

      { id: id, ok: true, result: dispatch(request['method'], request['params'] || {}) }
    rescue Refused, JSON::ParserError => e
      { id: id, ok: false, error: e.message }
    rescue Exception => e # rubocop:disable Lint/RescueException -- sent code may raise SystemExit or ScriptError, and neither may take SketchUp down
      { id: id, ok: false, error: "#{e.class}: #{e.message}", trace: (e.backtrace || []).first(8) }
    end

    def token?(given)
      return false unless given.is_a?(String) && given.bytesize == @token.bytesize

      given.bytes.zip(@token.bytes).reduce(0) { |difference, (a, b)| difference | (a ^ b) }.zero?
    end

    def dispatch(method, params)
      raise Refused, 'params is not a JSON object' unless params.is_a?(Hash)

      case method
      when 'status' then status
      when 'eval' then TOPLEVEL_BINDING.eval(text(params, 'code'), '(bridge eval)')
      when 'run' then run_file(text(params, 'path'), params['args'] || {})
      else raise Refused, "unknown method #{method.inspect}"
      end
    end

    def text(params, key)
      value = params[key]
      raise Refused, "params.#{key} must be a nonempty string" unless value.is_a?(String) && !value.empty?

      value
    end

    def status
      model = Sketchup.active_model
      {
        bridge: VERSION,
        sketchup: Sketchup.version,
        ruby: RUBY_VERSION,
        pid: Process.pid,
        model: model && { title: model.title, path: model.path, modified: model.modified?, scenes: model.pages.size }
      }
    end

    def run_file(path, args)
      raise Refused, "no routine file at #{path}" unless File.file?(path)

      scope = Object.new
      scope.instance_variable_set(:@args, args)
      scope.instance_eval(File.read(path, encoding: 'UTF-8'), path)
    end

    def reply(message)
      data = "#{encode(message)}\n"
      deadline = Time.now + WRITE_SECONDS
      until data.empty?
        written = @client.write_nonblock(data, exception: false)
        if written == :wait_writable
          return if Time.now > deadline

          IO.select(nil, [@client], nil, 0.05)
        else
          data = data.byteslice(written..-1)
        end
      end
    end

    def encode(message)
      JSON.generate(message)
    rescue StandardError => e
      JSON.generate(id: message[:id], ok: false, error: "the result is not JSON: #{e.class}: #{e.message}")
    end
  end

  unless file_loaded?(__FILE__)
    menu = UI.menu('Extensions').add_submenu('Automation Bridge')
    menu.add_item('Start') do
      start
      Sketchup.write_default(PREFERENCES, 'autostart', true)
      UI.messagebox(summary)
    end
    menu.add_item('Stop') do
      stop
      Sketchup.write_default(PREFERENCES, 'autostart', false)
      UI.messagebox(summary)
    end
    menu.add_item('Status') { UI.messagebox(summary) }
    Sketchup.add_observer(QuitObserver.new)
    start if Sketchup.read_default(PREFERENCES, 'autostart', true)
    file_loaded(__FILE__)
  end
end
