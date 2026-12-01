// Judge the writing, not the writer. Every post here is made up for the game.
var rules = (function () {
  var POSTS = [
    [1, "In today's fast-paced world, it's more important than ever to stay hydrated. Let's dive in!", "Stock opener, then \"let's dive in\", then nothing."],
    [0, "my neighbour has started leaving one (1) egg on my porch every morning. no note. up to 11 eggs", "An odd, exact detail nobody would invent to please everyone."],
    [1, "It's not just a sandwich. It's a journey. A testament to what bread can be.", "\"Not just X, it's Y\", and a testament."],
    [0, "Replaced the hall light switch today. Took 4 hours because the box behind it was a different box than the drawing said.", "Something happened, to someone, and it went wrong in a specific way."],
    [1, "Nobody is talking about this. 10 spoons that will change how you eat forever. Number 7 shocked me.", "A hook, a list and no spoon."],
    [0, "Does anyone else's dog refuse the left side of the couch or is mine haunted", "A real question with a joke that depends on it."],
    [1, "Gratitude is a tapestry woven from moments both big and small, each thread a vibrant reminder of our shared humanity.", "A tapestry, vibrant, and no moment named."],
    [0, "Bus was late so I counted pigeons. 31. One had a whole bagel.", "Small, particular and unpolished."],
    [1, "I hired a man with no experience. He was late. He was rude. I promoted him. Here's what it taught me about B2B sales.", "The parable that always ends in a lesson."],
    [0, "Correction to my post about tide times: I read the wrong column. High water is 14:10. Sorry to anyone who got wet.", "Corrects itself and gives a checkable fact."],
    [1, "Whether you're a beginner or a seasoned pro, there's something for everyone when it comes to doors.", "Promises everyone something, names nothing."],
    [0, "Third attempt at dad's goulash. Closer. I think he used the smoked paprika and never admitted it", "A history, a theory and a doubt."],
    [1, "Remember: every sunrise is a new opportunity. What's YOUR sunrise? Comment below!", "A platitude with a request for comments."],
    [0, "The museum has one sign that just says DO NOT and the rest has faded off. obeyed it to be safe", "A joke built on one thing somebody saw."],
    [1, "Unlock the power of lists. Here's why lists matter: 1. They list. 2. They organize. 3. They empower.", "Three points that are one point."],
    [0, "If you have the older model the screw is under the sticker. I spent a weekend learning this so you don't have to", "Useful, specific and earned."],
    [1, "As we navigate the ever-evolving landscape of soup, one thing is clear: the future is here.", "An evolving landscape. Of soup."],
    [0, "Lost: grey glove, left hand, outside the chemist. Sentimental value only, I still have the right one", "Plain, purposeful and a bit sad."],
    [1, "She was told she couldn't bake. So she baked. Now she's crying. I'm crying. We're all crying.", "Manufactured feeling, no facts."],
    [0, "Ranked every bench on the river path by back support. The one by the weir is a war crime", "Someone sat on all the benches."],
    [1, "Let that sink in. Read it again. Because the best leaders? They breathe.", "Pauses doing the work of an idea."],
    [0, "First frost. The tomato I kept outside as an experiment has ended the experiment", "A result."],
    [1, "Here are some delightful tips! Certainly, pets can be a wonderful addition. It's important to note that pets are animals.", "A leftover assistant voice, noting the obvious."],
    [0, "Can the person practising the trumpet solo on Mill Street please learn how it ends", "A complaint only a neighbour could make."],
  ];
  var ROUND = 10;

  function start(seed) { return { posts: shuffle(rng(seed), POSTS).slice(0, ROUND).map(function (p) { return { slop: p[0] === 1, text: p[1], why: p[2] }; }), at: 0, right: 0, streak: 0, longest: 0, last: null, over: false }; }
  function judge(s, slop) {
    if (s.over) return;
    var post = s.posts[s.at], right = post.slop === slop;
    s.right += right ? 1 : 0; s.streak = right ? s.streak + 1 : 0; s.longest = Math.max(s.longest, s.streak);
    s.last = { right: right, slop: post.slop, why: post.why };
    s.at++; s.over = s.at === s.posts.length;
  }
  return { start: start, judge: judge, score: function (s) { return s.right * 10 + s.longest; }, POSTS: POSTS, ROUND: ROUND };
})();
