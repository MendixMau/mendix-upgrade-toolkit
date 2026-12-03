package myown.impl;

import com.mendix.core.Core;
import com.mendix.systemwideinterfaces.core.IContext;

// a removed call written inside a string, a char-escaped string and a text block is text: never a hit, never rewritten;
// a /* or // inside a text block is text too, so the real call after it is still a hit
public class Lit {
	static final String HELP = "use Core.retrieveXPathQuery(ctx, xp) on Mendix 10";
	static final String QUOTED = "say \"Core.retrieveXPathQuery(c, x)\" here";
	static final char Q = '"';
	static final String BLOCK = """
		Core.retrieveXPathQuery(context, "//MyOwn.Item")
		""";
	static Object run(IContext ctx, String xp) throws Exception {
		return Core.retrieveXPathQuery(ctx, xp);
	}
	static Object after(IContext block, String after) {
		String v = """
			/* in block
			// and this
			""";
		return Core.retrieveXPathQuery(after, block);
	}
}
