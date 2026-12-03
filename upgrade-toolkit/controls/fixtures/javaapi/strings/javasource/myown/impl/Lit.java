package myown.impl;

import com.mendix.core.Core;
import com.mendix.systemwideinterfaces.core.IContext;

// a removed call written inside a string, a char-escaped string and a text block is text: never a hit, never rewritten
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
}
