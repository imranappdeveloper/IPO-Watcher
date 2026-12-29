// Reusable immediate-feedback quiz component for Indian IPO Course
(function () {
  function initQuizzes() {
    document.querySelectorAll('[data-quiz]').forEach(function (quiz) {
      var items = quiz.querySelectorAll('.quiz-item');
      var scoreEl = quiz.querySelector('.quiz-score');
      var answered = 0;
      var correctCount = 0;

      function updateScore() {
        if (!scoreEl) return;
        if (answered === 0) {
          scoreEl.textContent = 'Select an option to check your recall.';
        } else if (answered < items.length) {
          scoreEl.textContent = 'Progress: ' + answered + ' / ' + items.length + ' answered (' + correctCount + ' right)';
        } else {
          scoreEl.textContent = 'Done: ' + correctCount + ' / ' + items.length + ' correct.';
        }
      }

      items.forEach(function (item) {
        var answerIdx = parseInt(item.getAttribute('data-answer'), 10);
        var explanation = item.getAttribute('data-explanation') || '';
        var buttons = item.querySelectorAll('.quiz-btn');
        var feedback = item.querySelector('.quiz-feedback');
        var done = false;

        buttons.forEach(function (btn, idx) {
          btn.addEventListener('click', function () {
            if (done) return;
            done = true;
            answered += 1;

            buttons.forEach(function (b, bIdx) {
              b.disabled = true;
              if (bIdx === answerIdx) b.classList.add('correct');
            });

            if (idx === answerIdx) {
              correctCount += 1;
              if (feedback) {
                feedback.className = 'quiz-feedback show ok';
                feedback.textContent = 'Correct. ' + explanation;
              }
            } else {
              btn.classList.add('wrong');
              if (feedback) {
                feedback.className = 'quiz-feedback show err';
                feedback.textContent = 'Not quite. ' + explanation;
              }
            }
            updateScore();
          });
        });
      });

      updateScore();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initQuizzes);
  } else {
    initQuizzes();
  }
})();
