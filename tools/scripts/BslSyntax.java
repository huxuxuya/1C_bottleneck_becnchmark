import com.github._1c_syntax.bsl.parser.BSLLexer;
import com.github._1c_syntax.bsl.parser.BSLParser;
import org.antlr.v4.runtime.*;
import org.antlr.v4.runtime.atn.PredictionMode;
import java.nio.file.*;
import java.util.ArrayList;
import java.util.List;

public final class BslSyntax {
    static final class Errors implements ANTLRErrorListener<Object> {
        final List<String> messages = new ArrayList<>();
        @Override public <T> void syntaxError(Recognizer<T, ?> recognizer, T token, int line,
                int column, String message, RecognitionException error) {
            messages.add(line + ":" + (column + 1) + ": " + message);
        }
    }

    static Errors parse(IncrementalTokenStream stream, PredictionMode mode) {
        stream.seek(0);
        BSLParser parser = new BSLParser(stream);
        parser.getInterpreter().setPredictionMode(mode);
        Errors errors = new Errors();
        parser.removeErrorListeners();
        parser.addErrorListener(errors);
        parser.file();
        return errors;
    }

    static int check(Path file) throws Exception {
        String text = Files.readString(file);
        BSLLexer lexer = new BSLLexer(CharStreams.fromString(text.startsWith("\uFEFF") ? text.substring(1) : text));
        Errors lexical = new Errors();
        lexer.removeErrorListeners();
        lexer.addErrorListener(lexical);
        IncrementalTokenStream stream = new IncrementalTokenStream(lexer);
        stream.fill();
        Errors syntax = parse(stream, PredictionMode.SLL);
        if (!syntax.messages.isEmpty()) syntax = parse(stream, PredictionMode.LL);
        if (!syntax.messages.isEmpty()) {
            // bsl-parser 0.37.2 rejects a call split after a dot inside another call.
            // Retry only member access across lines, retaining original source positions.
            boolean retry = false;
            for (Token t : stream.getTokens()) {
                if (t.getType() != BSLLexer.DOT_TRAILING) continue;
                stream.seek(t.getTokenIndex());
                Token next = stream.LT(2);
                if (next.getType() == BSLLexer.IDENTIFIER && next.getLine() > t.getLine()) {
                    ((CommonToken)t).setType(BSLLexer.DOT);
                    retry = true;
                }
            }
            if (retry && parse(stream, PredictionMode.LL).messages.isEmpty()) {
                System.err.println(file + ": перенос после точки, проверено как доступ к члену");
                syntax.messages.clear();
            }
        }
        for (String msg : lexical.messages) System.err.println(file + ":" + msg);
        for (String msg : syntax.messages) System.err.println(file + ":" + msg);
        return lexical.messages.size() + syntax.messages.size();
    }

    public static void main(String[] args) throws Exception {
        int errors = 0;
        for (String path : args) errors += check(Path.of(path));
        System.out.printf("BSL: файлов %d, синтаксических ошибок %d%n", args.length, errors);
        if (errors != 0) System.exit(1);
    }
}
